"""017 browser-only diagnostics for INT-011 and INT-066. Run with no service or external network."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

from batch import FE, ROOT, git, read_pins, require
from engineering import tap
from evidence import checked_group, context
from goal_flows import replace_once
from message_states import unique
from replay import Journal, interruptible
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import theme
from web_lab import JOBS, run_browser, setup_web

FILES = {
    "A": (
        "workspace/interaction-delivery.mjs",
        "c0c31fcfa9721b1ed4bb73a7c803b11f3518278d8635556db9babf7f881f5b65",
    ),
    "D": ("tab-sessions.mjs", "2471557cb83d1361f81583747225e7891307c44582fc4fdd033cdb40abac8478"),
}
BROWSER = {"A": ("firefox", "touch"), "D": ("chromium", "desktop")}
TEST = "chat: mobile attachment removal stays reachable above the keyboard without scrolling"
CHOOSER = ("armed", "picked", "visible", "removed")
SIZES = [(375, 320, 1), (375, 402, 1), (375, 667, 1), (320, 320, 2)]


def chooser(source):
    # No additional awaits before the picker or between tap and setFiles.
    first, rest = source.split("test('chat: text files stay", 1)
    for match, stage in (
        ("        const picker = page.waitForEvent('filechooser')", "armed"),
        ("        await file.waitFor()", "visible"),
        ("        assert.equal(await input.inputValue(), draft)", "removed"),
    ):
        marker = f"console.log('INT picker {stage}', width, height, count)"
        if stage == "armed":
            marker += """\n        page.once('filechooser', () => console.log('INT picker picked', width, height, count))"""
        first = replace_once(first, match, match + "\n        " + marker)
    return first + "test('chat: text files stay" + rest


def attachment_result(log, failed, observe):
    totals = tap(log, failed=failed)
    match = re.findall(r"^(not ok|ok) ([0-9]+) - " + re.escape(TEST) + r"$", log, re.M)
    require(len(match) == 1, "Missing mobile test or unexpected skip")
    samples = re.findall(r"^# INT picker (armed|picked|visible|removed) (\d+) (\d+) (\d+)$", log, re.M)
    records = [[kind, *map(int, size)] for kind, *size in samples]
    ok = match[0][0] == "ok"
    if observe and ok:
        require(records == [[kind, *size] for size in SIZES for kind in CHOOSER], "Partial attachment trace")
    return dict(tap=totals, caseNumber=int(match[0][1]), targetPassed=ok, steps=records)


START = """  await first.emulateMedia({ colorScheme: 'dark' })
  await chooseTheme('system')
  await assertPalette('system', 'dark', 'dark')"""
REVERSE = """  await chooseTheme('system')
  await assertPalette('system', 'light', 'light')
  await first.emulateMedia({ colorScheme: 'dark' })
  await assertPalette('system', 'dark', 'dark')"""
HOLD = """  const release = Promise.withResolvers()
  const path = origin + '/api/v2/appearance'
  await first.route(path, async route => {
    if (route.request().method() === 'PUT') await release.promise
    await route.fallback()
  })
  await first.emulateMedia({ colorScheme: 'dark' })
  const sending = first.waitForRequest(r => r.url() === path && r.method() === 'PUT')
  const saving = chooseTheme('system')
  saving.catch(() => {})
  try {
    await sending
    await assertTheme(first, 'dark')
    const stale = await first.evaluate(() => window.__reviewPoint())
    assert.equal(stale.preference, 'dark')
    assert.equal(stale.media, 'dark')
    assert.equal(stale.root, 'dark')
    assert.equal(stale.scheme, 'dark')
    assert.equal(stale.tint, 'dark')
    assert.deepEqual(network, [['start','PUT']])
    console.log('INT point early ' + JSON.stringify(stale))
  } finally {
    release.resolve()
  }
  await saving
  await first.unroute(path)
  await assertPalette('system', 'dark', 'dark')"""


def observe(source, name):
    start = replace_once(
        theme.BEFORE,
        "    sample('initial')",
        """    window.__reviewPoint = () => { sample('after'); return events.pop() }
    sample('initial')""",
    )
    marker = "    assert.equal((await response.json()).settings.theme, preference)"
    ack = """    if (preference === 'system') {
      const ack = await first.evaluate(() => window.__reviewPoint())
      console.log('INT point saved ' + JSON.stringify(ack))
    }"""
    source = replace_once(source, marker, marker + "\n" + ack)
    marker = "    assert.equal(await theme(first).inputValue(), preference)"
    source = replace_once(source, marker, marker + "\n" + ack.replace("point saved ", "point applied "))
    start += {"media": START, "menu": REVERSE, "hold": HOLD}[name]
    return replace_once(source, START, start + theme.AFTER)


def theme_result(log, name, failed):
    finished = log.splitlines().count(theme.PASS) == 1
    require(failed or finished, "No tab completion marker")
    if name in ("old", "current"):
        return dict(finished=finished)
    rows = [
        json.loads(line[len(theme.TAG) :], object_pairs_hook=unique)
        for line in log.splitlines()
        if line.startswith(theme.TAG)
    ]
    require(len(rows) == 1, "Missing theme trace")
    data = theme.trace(rows[0])
    points = {}
    expected = ["early", "saved", "applied"] if name == "hold" else ["saved", "applied"]
    for key, raw in re.findall(r"^INT point (early|saved|applied) (.+)$", log, re.M):
        row = json.loads(raw, object_pairs_hook=unique)
        require(
            key not in points
            and row.keys() == data["events"][0].keys()
            and row["kind"] == "after"
            and type(row["us"]) is int
            and 0 <= row["us"] <= data["events"][-1]["us"]
            and all(
                v in ("light", "dark", "system", "other") for k, v in row.items() if k not in ("kind", "us")
            ),
            "Unexpected palette sample",
        )
        points[key] = row
    if not failed:
        require(
            list(points) == expected
            and data["complete"]
            and data["network"] == [["start", "PUT"], ["200", "PUT"]],
            "Missing acknowledged choice",
        )
        require(points["applied"]["preference"] == "system", "Stale preference")
        require(
            all(
                r["preference"] == "system" and r["media"] == r["root"] == r["scheme"] == r["tint"] == "dark"
                for r in data["events"][-3:]
            ),
            "Incomplete dark palette",
        )
    return dict(finished=finished, points=points, **data)


def command(test, name):
    if name in ("attachments", "workspace"):
        return JOBS[name], test
    if name == "current":
        return ["node", "frontend/tests/tab-sessions.mjs"], test
    if name == "old":
        pin = read_pins(ROOT / "integration/batches/015.json")[FE]
        script = git(ROOT, "show", pin + ":rust-frontend/tests/tab-sessions.mjs")
        require(sha256(script).hexdigest() == theme.SCRIPT, "Wrong 015 fixture")
    elif name == "picker":
        script = chooser(test.read_text()).encode()
    else:
        script = observe(test.read_text(), name).encode()
    extra = test.with_name("int-" + name + ".mjs")
    with extra.open("xb") as out:
        out.write(script)
    entry = "frontend/tests/" + ("workspace/" if name == "picker" else "") + extra.name
    return ([*JOBS["attachments"][:-1], entry] if name == "picker" else ["node", entry]), extra


def execute(root, browsers, group, folder, journal):
    pins = read_pins(ROOT / "integration/batches/017.json")
    journal.data.update(pins=pins, runner=digest(Path(__file__)), serviceStarted=False)
    src = context(root, pins)
    target, proof = checked_group(root, src, group)
    journal.data.update(batch=src[0]["batch"])
    journal.data["groups"][group] = dict(run=proof["run"], web=proof["frontendSha256"])
    journal.phase = "prepare"
    journal.save("running")
    lab = folder / "lab"
    source, dist = setup_web(lab, root, pins, target, "A" if group == "A" else "B")
    test = source / "frontend/tests" / FILES[group][0]
    for key in journal.keys:
        _, name, engine, _ = key
        journal.phase = "browser"
        journal.emit(key, "started")
        require(
            manifest(dist)["sha256"] == proof["frontendSha256"] and digest(test) == FILES[group][1],
            "Stale fixture",
        )
        cmd, probe = command(test, name)
        before = digest(probe)
        code = run_browser(source, browsers, lab, engine, name, cmd).returncode
        log = lab / (name + ".log")
        require(
            digest(probe) == before and manifest(dist)["sha256"] == proof["frontendSha256"], "Changed fixture"
        )
        data = dict(exit=code, logSha256=digest(log), script=before)
        try:
            raw = log.read_text()
            result = (
                attachment_result(raw, bool(code), name == "picker")
                if group == "A"
                else theme_result(raw, name, bool(code))
            )
            passed = not code and result.get("targetPassed", True)
            journal.emit(key, "passed" if passed else "failed", **data, **result)
        except (TypeError, ValueError, KeyError):
            journal.emit(key, "invalid-report", **data)
        print(name, code, flush=True)


def run(matrix, browsers, folder, group, items):
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use a private Linux venv",
    )
    require(
        folder.resolve() == folder
        and not folder.is_relative_to("/tmp")
        and all(not folder.is_relative_to(base) for base in (matrix, browsers, Path(sys.prefix)))
        and (not folder.is_relative_to(ROOT) or folder.is_relative_to(ROOT / ".local")),
        "Private output required",
    )
    choices = (
        ("attachments", "workspace", "picker")
        if group == "A"
        else ("old", "current", "media", "menu", "hold")
    )
    require(len(set(items)) == len(items) and set(items) <= set(choices), "Invalid or repeated scenario")
    os.umask(0o077)
    folder.mkdir(mode=0o700)
    journal = Journal(folder, [(group, name, *BROWSER[group]) for name in items or choices])
    with interruptible():
        try:
            execute(matrix, browsers, group, folder, journal)
        except BaseException as exc:
            journal.data["exception"] = type(exc).__name__
            journal.failed = True
            journal.finish(isinstance(exc, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("A", "D"))
    parser.add_argument("--jobs", nargs="+", default=[])
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    sys.exit(
        run(
            args.matrix.resolve(strict=True),
            args.browsers.resolve(strict=True),
            args.output.absolute(),
            args.group,
            args.jobs,
        )
    )
