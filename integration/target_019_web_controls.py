"""019 A supplemental browser controls. Retain each failed domain run and distinguish virtual clocks."""

import argparse
from pathlib import Path
import subprocess
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
from receipt_guard_probe import once
from scripts.build.common import digest
import target_019_web as web
import web_lab

SESSION = "session-list-store"
ACTIVE = "account-recovery"
MODES = ("original", "cache", "wall")
ACTIVE_SCRIPT = "be1eb330a1f9567ece5bd8c5ce4cf65b62df8fa43b007aa4596bb98658dbde3c"
SESSION_SCRIPT = "40d6a474c2de181d7298b6ec9edff1ee70cc2907383030e89cf8946f38b62c16"


def wall_clock(text):
    text = once(text, "    await page.clock.install()\n", "")
    step = "    await page.clock.runFor(10500)"
    require(text.count(step) == 2, "Review repeated polling windows")
    text = text.replace(step, "    await page.waitForTimeout(10500)")
    text = once(
        text,
        "    // Exercise two workspace poll cycles",
        "    const begin = performance.now()\n    // Exercise two workspace poll cycles",
    )
    return once(
        text,
        "    assert.equal(reads, 2)\n    assert.equal(await page.locator('.workspace')",
        """    const duration = Math.floor(performance.now() - begin)
    assert.ok(duration >= 21000)
    console.log('INT031.elapsed',duration)
    assert.equal(reads, 2)
    assert.equal(await page.locator('.workspace')""",
    )


def with_cache(src):
    # Allow writes only inside a single new disposable Vite cache. No product source is writable.
    path = src / "frontend/node_modules/.vite"
    path.mkdir()

    def run(command, **kwargs):
        pos = command.index("--chdir")
        return subprocess.run(command[:pos] + ["--bind", path, path] + command[pos:], **kwargs)

    return bound(
        web_lab.run_browser,
        subprocess=SimpleNamespace(run=run, STDOUT=subprocess.STDOUT, DEVNULL=subprocess.DEVNULL),
    )


def control(mode):
    require(mode in MODES, "Unknown UI input")
    name = ACTIVE if mode == "wall" else SESSION
    suite = {name: web.SUITES[name][-1:]}
    cmd = bound(web.command, SUITES=suite)
    parse = bound(web.outcome, SUITES=suite)

    def inputs(engines):
        return [("A", name, "chromium", "mixed")] if mode == "wall" else [("A", name, "node", "domain")]

    def launch(src, *args):
        path = src / cmd(name)[-1]
        if mode == "wall":
            require(digest(path) == ACTIVE_SCRIPT, "Different identity fixture")
            path.write_text(wall_clock(path.read_text()))
        else:
            require(digest(path) == SESSION_SCRIPT, "Different pagination fixture")
        run = with_cache(src) if mode == "cache" else web_lab.run_browser
        return run(src, *args)

    lab = SimpleNamespace(setup_web=web_lab.setup_web, run_browser=launch)
    base = bound(web.execute, command=cmd, outcome=parse, web_lab=lab, __file__=__file__)

    def execute(matrix, folder, browsers, journal):
        journal.data.update(control=mode, sharedRunner=digest(Path(web.__file__)))
        return base(matrix, folder, browsers, journal)

    return bound(web.run, inputs=inputs, execute=execute)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("mode", choices=MODES)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    raise SystemExit(
        control(args.mode)(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            args.browsers.resolve(strict=True),
            ["chromium"],
        )
    )
