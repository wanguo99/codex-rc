"""019 A INT-003. Isolate a Vite teardown between two test registrations using the reviewed fixture."""

import argparse
from pathlib import Path
import re
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
from engineering import tap
from receipt_guard_probe import once
from scripts.build.common import digest
import target_019_web as web
from target_019_web_controls import SESSION, SESSION_SCRIPT
import web_lab

MODES = ("full", "import")
LATE = "const { runCatalogRefresh, continueCatalog } = await vite.ssrLoadModule('/src/workspace/catalogRefresh.ts')"
EARLY = "const { useSessionDrafts } = await vite.ssrLoadModule('/src/workspace/draftsStore.ts')"


def move_import(text):
    require(text.index(EARLY) < text.index("\ntest(") < text.index(LATE), "Review Vite registration order")
    return once(once(text, LATE + "\n", ""), EARLY, EARLY + "\n" + LATE)


def full_outcome(name, text, code):
    require(name == SESSION, "Expected session list domain suite")
    counts = tap(text, failed=bool(code))
    cases = re.findall(r"^(ok|not ok) ([0-9]+) - (.+)$", text, re.M)
    labels = [s for _, _, s in cases]
    require(
        len(cases) == counts["tests"] == counts["pass"] + counts["fail"] and len(cases) > 1, "Incomplete TAP"
    )
    require([int(i) for _, i, _ in cases] == list(range(1, len(cases) + 1)), "Changed TAP order")
    require(sum(flag == "ok" for flag, _, _ in cases) == counts["pass"], "Changed verdict")
    require(labels.count(web.SUITES[SESSION][0]) == 1, "Missing or duplicate INT-003")
    return counts


def control(mode):
    require(mode in MODES, "Unknown domain input")

    def command(name):
        return [
            part
            for part in web.command(name)
            if not (mode == "full" and part.startswith("--test-name-pattern="))
        ]

    def launch(src, *args):
        script = src / command(SESSION)[-1]
        require(digest(script) == SESSION_SCRIPT, "Changed session-list input")
        if mode == "import":
            script.write_text(move_import(script.read_text()))
        return web_lab.run_browser(src, *args)

    lab = SimpleNamespace(setup_web=web_lab.setup_web, run_browser=launch)
    base = bound(
        web.execute,
        command=command,
        outcome=full_outcome if mode == "full" else web.outcome,
        web_lab=lab,
        __file__=__file__,
    )

    def execute(matrix, folder, browsers, journal):
        journal.data.update(control=mode, sharedRunner=digest(Path(web.__file__)))
        return base(matrix, folder, browsers, journal)

    return bound(web.run, inputs=lambda _: [("A", SESSION, "node", "domain")], execute=execute)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("mode", choices=MODES)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    raise SystemExit(
        control(args.mode)(
            args.matrix.resolve(strict=True), args.output.absolute(), args.browsers.resolve(strict=True), []
        )
    )
