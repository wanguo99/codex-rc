"""Isolate the menu-to-plan return in 018's Python reference leg of chat_controls."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path

from batch import BE, ROOT, git, require
from candidate_controls import bound
from evidence import checked_group, context
from order_023_seen_results import read
from recheck_timing import program
import service_018 as base
from scripts.build.common import digest
from timing_review import change

NAME = "chat_controls"
MODES = ("raw", "hit", "repeat", "control", "stable")
PYTHON = {
    "test_rust_chat_controls.py": "b83b33b216d3a382ce02def5894f43ef640841ed18e0b757f2c6cae1fa4de12e",
    "test_rust_workspace_frames.py": "9b70ca7482ad9815b9b0d5edff5d021d41371c6893e9a4bf0deba3b29acd56ae",
    "rust_regression.py": base.DRIVER,
}
SELECT = """
import sys
sys.path.insert(0,'scripts')
import rust_regression as driver
assert "chat_controls" in driver.SUITES and "chat_controls" not in driver.SELF_ISOLATED
assert "chat_controls" not in driver.OPTIONS
driver.OPTIONS["chat_controls"]=["--case","disabled","--python-only"]
driver.main()
"""
STAGE = "menu to plan and back to the same menu"
POINT = """
          stats.x = Math.round(event.touches[0].clientX)
          stats.y = Math.round(event.touches[0].clientY)
          stats.button = hit('button')
          stats.summary = hit('summary')
          stats.modeSwitch = hit('.plan-mode')
          stats.direct = Number(document.elementFromPoint(stats.x,stats.y) === target)
"""
CONTROL = """
  const y = fromMenu ? await target.evaluate((_, x) => {
    const root = document.querySelector('.plan-window .dialog-body')
    for (const element of root.querySelectorAll('summary,button.plan-mode')) {
      const r = element.getBoundingClientRect()
      const y = Math.floor(r.top + r.height / 2)
      if (y>=0 && y<innerHeight && element.contains(document.elementFromPoint(x, y))) return y
    }
    throw new Error('No visible control at original x')
  }, start) : box.y + Math.min(55, box.height / 2)
"""
OBSERVE = """
  } finally {
    if (measured) {
      const counts = await page.evaluate(() => ({
        ...window.__gestureCounts,
        plans: document.querySelectorAll('.plan-window').length,
        menus: document.querySelectorAll('.session-menu-dialog').length,
      }))
      console.error('INT061_TOUCH', JSON.stringify({ ...counts, revision, reads: details.length }))
    }
  }
"""


def scripts(pins, mode):
    require(mode in MODES, "Unknown input")
    name, raw, probe = program(pins, NAME, "stable" if mode == "stable" else "hit")
    if mode == "raw":
        return name, raw, raw
    text = change(
        probe.decode(),
        "stats.header = hit('.plan-window .dialog-header')",
        "stats.header = hit('.plan-window .dialog-header')" + POINT,
    )
    marker = "  const panel = plan(page)"
    text = change(text, marker, marker + f"\n  const measured = !terminal && stage === '{STAGE}'")
    if mode == "control":
        text = change(
            text,
            "async function drag({ cdp }, target, start, distance) {",
            "async function drag({ cdp }, target, start, distance, fromMenu=false) {",
        )
        text = change(text, "  const y = box.y + Math.min(55, box.height / 2)", CONTROL)
        text = change(
            text, "await drag(phone, title, 75, 170)", "await drag(phone, title, 75, 170, measured)"
        )
    text = change(text, "  await drag(phone, title,", "  try {\n  await drag(phone, title,")
    text = change(text, "\n}\n\nasync function backFromMenu", OBSERVE + "\n}\n\nasync function backFromMenu")
    text = change(
        text,
        "  await readPlan(phone, before)",
        "  await readPlan(phone, before)\n  if (!terminal) console.error('INT061_DETACHED')",
    )
    text = change(
        text,
        "  stage = 'restore and save defaults'",
        """  if (!terminal) {
    assert.equal(phone.details.length, before+1)
    assert.equal(revision, 2)
    assert.equal(desktop.writes + phone.writes, revision)
    console.error('INT061_RETURNED')
  }
  stage = 'restore and save defaults'""",
    )
    return name, raw, text.encode()


def candidate(matrix):
    pins, ids = bound(base.reviewed, SUITES=[NAME])([NAME])
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "D")
    original = read(ROOT / "docs/acceptance/018/matrix.json")
    require(source[0]["batch"] == original["batch"] and proof == original["groups"]["D"], "Wrong 018 D")
    for name, expected in PYTHON.items():
        require(
            sha256(git(ROOT, "show", pins[BE] + ":scripts/" + name)).hexdigest() == expected,
            "Changed Python selector",
        )
    return pins, ids, target, proof


def run(args):
    args.matrix = args.matrix.resolve(strict=True)
    pins, _, _, _ = candidate(args.matrix)
    parent = args.output.absolute().parent.stat()
    require(parent.st_uid == os.geteuid() and not parent.st_mode & 0o077, "Private parent required")
    args.pair, args.suite = "D", [NAME]
    name, raw, probe = scripts(pins, args.mode)

    def stage(*inputs):
        lab = base.stage(*inputs)
        for file, expected in PYTHON.items():
            require(digest(lab / "scripts" / file) == expected, "Wrong staged fixture")
        path = lab / name
        require(
            path.read_bytes() == raw and path.stat().st_nlink == 1 and path == path.resolve(),
            "Private source required",
        )
        if probe != raw:
            path.write_bytes(probe)
        return lab

    command = bound(base.command, REGISTER=SELECT)
    execute = bound(base.execute, stage=stage, command=command)
    return bound(
        base.run, reviewed=bound(base.reviewed, SUITES=args.suite), execute=execute, __file__=__file__
    )(args)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("mode", choices=MODES)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(cli.parse_args()))
