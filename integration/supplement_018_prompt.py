"""INT-006. Compare management-only editing on the two 018 pages with synthetic HTTP replies."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import FE, ROOT, git, require
from candidate_controls import bound
from evidence import checked_group, context
from goal_flows import replace_once
from priority_018_web import outcome
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from upload_018 import fixed
from web_lab import run_browser, setup_web

BASE = ROOT / "docs/acceptance/018"
BATCH = "6a8307a74bd44900a0c20c5c0cc4cd73"
ORIGINAL = "rust-frontend/tests/fe13/prompt-save.test.mjs"
SOURCE = "ec7059df96d187e5cc6b6e0f2263fa6d051c35e7ff13348a42906b6bc35c98d9"
PREFIX = "W15-128–132/158/160/164/165 prompt confirmation belongs to the submitted edit · "
MODES = ["edited", "composition", "cancel", "retyped"]
ENGINES = ("chromium", "webkit", "firefox")
CASES = [PREFIX + mode for mode in MODES]
validate = bound(outcome, SUITES={"management": CASES})


def instrument(raw):
    """Add management and reopening preconditions without changing any existing assertion."""
    require(sha256(raw).hexdigest() == SOURCE, "Review changed 018 prompt test")
    ready = "      await open.click()"
    text = replace_once(
        raw.decode(),
        ready,
        """      await panel.getByText(/管理常用提示词/).waitFor()
      assert.equal(await page.getByLabel('会话消息输入').count(), 0)
      assert.equal(await saved.first().getAttribute('aria-disabled'), 'true')
      const sent = []
      page.on('request', (req) => {
        if (req.method() === 'POST' && new URL(req.url()).pathname.endsWith('/messages')) sent.push(1)
      })
"""
        + ready,
    )
    focus = "          await saved.first().focus()"
    text = replace_once(
        text,
        focus,
        """          await button(panel, '关闭常用提示词').click()
          await panel.waitFor({ state: 'detached' })
          await button(page, '常用提示词').click()
          await panel.getByText(/管理常用提示词/).waitFor()
          assert.equal(await editor.count(), 0)
"""
        + focus,
    )
    done = "        assert.deepEqual([commandWrites, lifecycleWrites, interactionWrites], [[], [], []])"
    return replace_once(
        text,
        done,
        done
        + """
        assert.equal(sent.length, 0)
        assert.equal(await saved.first().getAttribute('aria-disabled'), 'true')
        assert.equal(await page.getByLabel('会话消息输入').count(), 0)
        console.log('MANAGEMENT ' + JSON.stringify([mode, log.map((r) => r.revision), sent.length]))""",
    ).encode()


def summary(text, code):
    report = validate("management", text, code)
    failed = set(report.get("failedTests", []))
    rows = [json.loads(raw) for raw in re.findall(r"^# MANAGEMENT (.+)$", text, re.M)]
    expected = [
        [mode, [0, 1] if mode in ("edited", "composition") else [0], 0]
        for i, mode in enumerate(MODES, 1)
        if i not in failed
    ]
    require(json.dumps(rows) == json.dumps(expected), "Unexpected prompt requests or missing checks")
    return dict(report, verified=rows)


def run(matrix, output, groups, engines):
    os.umask(0o077)
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use locked venv")
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix)
        and not output.parent.stat().st_mode & 0o077,
        "Use private output",
    )
    require(len(set(groups)) == len(groups) and len(set(engines)) == len(engines), "Duplicate input")
    pins = fixed()
    src = context(matrix, pins)
    public = json.loads((BASE / "matrix.json").read_bytes())
    require(src[0]["batch"] == public["batch"] == BATCH, "Unexpected matrix")
    tool = instrument(git(ROOT, "show", pins[FE] + ":" + ORIGINAL))
    script = sha256(tool).hexdigest()
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    output.mkdir()
    attempt = uuid4().hex
    pattern = "^(?:" + "|".join(map(re.escape, CASES)) + ")$"
    failed = False
    with (output / "results.jsonl").open("x") as stream:
        for group in groups:
            target, proof = checked_group(matrix, src, group)
            require(public["groups"][group] == proof, "Wrong product")
            with TemporaryDirectory(dir=output) as temp:
                source, dist = setup_web(Path(temp) / "lab", matrix, pins, target, group)
                path = source / "frontend/tests/fe13/management-supplement.test.mjs"
                path.parent.mkdir(exist_ok=True)
                with path.open("xb") as handle:
                    handle.write(tool)
                cmd = ["node", "--test", "--test-concurrency=1", "--test-name-pattern=" + pattern, str(path)]
                for engine in engines:
                    require(
                        manifest(dist)["sha256"] == proof["frontendSha256"] and digest(path) == script,
                        "Modified page or test",
                    )
                    label = group + "-" + engine
                    code = run_browser(source, browsers, output, engine, label, cmd).returncode
                    log = output / (label + ".log")
                    row = dict(
                        attempt=attempt,
                        group=group,
                        engine=engine,
                        batch=BATCH,
                        run=proof["run"],
                        web=proof["frontendSha256"],
                        runner=digest(Path(__file__)),
                        source=SOURCE,
                        script=script,
                        log=digest(log),
                        exit=code,
                        tap=summary(log.read_text(), code),
                    )
                    print(json.dumps(row, separators=(",", ":")), file=stream, flush=True)
                    print(label, code, flush=True)
                    failed |= code != 0
    return int(failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--groups", nargs="+", choices=["A", "B"], default=["A", "B"])
    cli.add_argument("--engines", nargs="+", choices=ENGINES, default=ENGINES)
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.output.absolute(), args.groups, args.engines))
