"""INT-011 on 018 A. Replay the exact neighbors and record passive Firefox touch diagnostics."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

from batch import ROOT, require
from candidate_controls import bound
import catalog_recheck_web as web
from goal_flows import replace_once
from priority_018_web import outcome
from replay import Journal, interruptible
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import supplement_018_picker as picker
import supplement_018_picker_workspace as workspace

INPUTS = workspace.INPUTS | {
    "tests/workspace/interaction-delivery.mjs": picker.FILES["A"][1],
    "tests/workspace/session-scope.mjs": "c0e7ca2478f5f4e26a561b21997db8e91027f97d2efcea2698fcd743064e7b07",
    "tests/workspace/fixture.mjs": "c825aa718665ae3d446c4086bd66b09787ee752cddb529d191899f3ed1d478d7",
    "tests/workspace/login.mjs": "20b682adb8b071e395bd8c00d335952c077f440a7dad92e24b50028a81452793",
}
TRIO = [
    "preferences: mobile pin divider follows all pinned devices and disappears for one group",
    web.TEST,
    "chat: text files stay scoped and retry independently after a rejected send",
]
CASES = {"neighbors": TRIO, "observed": TRIO, "solo": [web.TEST]}
tap = bound(outcome, SUITES=CASES)
BEGIN = """
      const stages = [], issues = []
      const start = performance.now()
      function mark(kind) { stages.at(-1).push([kind, Math.round(performance.now()-start)]) }
      page.on('pageerror', () => issues.push('error'))
      page.on('crash', () => issues.push('crash'))
      page.on('console', message => {
        if (/file picker|user activation|file chooser/i.test(message.text())) issues.push('picker')
      })
      await page.addInitScript(() => {
        const events = []
        window.__pickerEvents = events
        let recording = false
        for (const type of ['input','change','focus','blur','pointerdown','pointerup','pointercancel',
                            'touchstart','touchend','touchcancel','mousedown','mouseup','click']) {
          window.addEventListener(type, event => {
            const target = event.target
            if (!(target instanceof Element)) return
            const editor = target.matches('textarea')
            if (type === 'input' && editor) recording = true
            if (!recording) return
            const button = target.closest('button')
            const kind = editor ? 'editor' : target.matches('input[type=file]') ? 'file'
              : button?.getAttribute('aria-label') === '添加附件' ? 'add' : button ? 'button' : 'other'
            const p = event.changedTouches?.[0] ?? event
            events.push([Math.round(performance.now()),type,kind,Math.round(p.clientX??-1),
                         Math.round(p.clientY??-1),+event.isTrusted,+!!button?.disabled,
                         +!!navigator.userActivation?.isActive])
          }, {capture:true,passive:true})
        }
      })
      try {
"""
END = """
      } finally {
        const events = await page.evaluate(() => window.__pickerEvents)
        console.log('INT fire ' + JSON.stringify({stages,events,issues}))
      }
"""


def observe(code):
    first, rest = code.split("test('chat: text files stay", 1)
    for marker, extra in (
        ("      const { page, sessionRow, commandWrites, writes } = ctx", BEGIN),
        (
            "        const picker = page.waitForEvent('filechooser')",
            "\n        stages.push([width,height,count]); mark('armed')"
            "\n        picker.then(() => mark('picked'), () => mark('rejected'))",
        ),
        (
            "        await page.getByRole('button', { name: '添加附件', exact: true }).tap()",
            "\n        mark('tapped')",
        ),
        ("        await file.waitFor()", "\n        mark('visible')"),
        ("        assert.equal(await input.inputValue(), draft)", "\n        mark('removed')"),
    ):
        first = replace_once(first, marker, marker + extra)
    marker = "    },\n    { viewport:"
    first = replace_once(first, marker, END + marker)
    return first + "test('chat: text files stay" + rest


def build(source):
    for path, expected in INPUTS.items():
        require(digest(source / path) == expected, "Changed 018 source")
    script = source / "tests/workspace/interaction-delivery.mjs"
    entry = source / "tests/workspace-domains.mjs"
    extra = script.with_name("int-fire.mjs")
    observed = entry.with_name("int-domains.mjs")
    with extra.open("x") as fd:
        fd.write(observe(script.read_text()))
    with observed.open("x") as fd:
        fd.write(
            replace_once(
                entry.read_text(), "./workspace/interaction-delivery.mjs", "./workspace/int-fire.mjs"
            )
        )
    return {str(p.relative_to(source)): digest(p) for p in (extra, observed)}


def command(job):
    entry = "workspace-domains" if job == "neighbors" else "int-domains"
    pattern = "^(?:" + "|".join(map(re.escape, CASES[job])) + ")$"
    return ["node", "--test", "--test-name-pattern=" + pattern, "frontend/tests/" + entry + ".mjs"]


def execute(matrix, browsers, folder, journal):
    pins = picker.fixed()
    src = web.context(matrix, pins)
    target, proof = web.checked_group(matrix, src, "A")
    public = json.loads((ROOT / "docs/acceptance/018/matrix.json").read_bytes())
    require(public["batch"] == src[0]["batch"] and public["groups"]["A"] == proof, "Wrong matrix")
    journal.data.update(batch=public["batch"], pins=pins, runner=digest(Path(__file__)), serviceStarted=False)
    journal.data["groups"]["A"] = dict(run=proof["run"], web=proof["frontendSha256"])
    journal.phase = "prepare"
    journal.save("running")
    source, dist = web.setup_web(folder / "lab", matrix, pins, target, "A")
    scripts = build(source / "frontend")
    journal.data["scripts"] = scripts
    journal.phase = "browser"
    journal.save("running")

    def check():
        require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed page")
        for path, expected in (INPUTS | scripts).items():
            require(digest(source / "frontend" / path) == expected, "Changed script")

    for key in journal.keys:
        _, name, engine, _ = key
        job = name.split("-")[0]
        journal.emit(key, "started")
        check()
        result = web.run_browser(source, browsers, folder, engine, name, command(job))
        check()
        log = folder / (name + ".log")
        fields = dict(exit=result.returncode, logSha256=digest(log))
        try:
            counts = tap(job, log.read_text(), result.returncode)
        except ValueError:
            journal.emit(key, "invalid-report", **fields)
        else:
            journal.emit(key, "failed" if result.returncode else "passed", **fields, tap=counts)
        print(name, result.returncode, flush=True)


def run(matrix, folder, jobs, repeat):
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use private venv",
    )
    require(
        folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix)
        and not folder.parent.stat().st_mode & 0o077,
        "Use fresh private output",
    )
    require(1 <= repeat <= 12 and len(set(jobs)) == len(jobs), "Unexpected selection")
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    os.umask(0o077)
    folder.mkdir()
    keys = [("A", f"{job}-{i + 1}", "firefox", "touch") for i in range(repeat) for job in jobs]
    journal = Journal(folder, keys)
    with interruptible():
        try:
            execute(matrix, browsers, folder, journal)
        except BaseException as exc:
            journal.failed = True
            journal.data["exception"] = type(exc).__name__
            journal.finish(isinstance(exc, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--jobs", nargs="+", choices=CASES, default=list(CASES))
    cli.add_argument("--repeat", type=int, default=1)
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.output.absolute(), args.jobs, args.repeat))
