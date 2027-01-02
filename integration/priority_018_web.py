"""018 A focused UI controls. Execute the candidate's unmodified Node tests without network access."""

import argparse
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins, require
from engineering import tap
from evidence import checked_group, context
from priority_018 import PINS, PINS_SHA
from replay import Journal, interruptible
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser, setup_web

SUITES = {
    "interaction-delivery": [
        "INT-002/047: a new signed question follows an empty detail, delayed index " + flag
        for flag in ("false", "true")
    ],
    "operation-receipts": [
        *(
            f"MR06 retry preflight {reason} at {width}"
            for reason in ("revoked", "offline", "epoch")
            for width in (375, 1280)
        ),
        "INT-004: detached preflight hides all previews until reverified, without replay",
        "INT-005: same operation and thread on two targets have independent automatic receipt checks",
    ],
    "plan-mode": [
        "Plan: switches isolate reused thread IDs, previous subscriptions and unknown modes",
        *(
            f"Plan: verified control after a late {name} receipt keeps the request on its turn"
            for name in (
                "update",
                "regenerate",
                "clarification",
                "steer ended",
                "turn replaced",
                "new input only",
                "new reply only",
            )
        ),
    ],
}


def outcome(name, text, code):
    """A clean exit with a stale filter, partial TAP, skipped input or repeated name is not a pass."""
    report = tap(text, failed=bool(code))
    cases = re.findall(r"^(ok|not ok) ([0-9]+) - (.+)$", text, re.M)
    expected = SUITES[name]
    require(len(cases) == report["tests"] == len(expected), "Missing or extra inputs")
    require([s for _, _, s in cases] == expected, "Changed or skipped input")
    require([int(n) for _, n, _ in cases] == list(range(1, len(expected) + 1)), "Unexpected case order")
    require(report["pass"] + report["fail"] == len(expected), "Incomplete TAP")
    return report


def execute(matrix, folder, browsers, journal):
    require(digest(PINS) == PINS_SHA, "Wrong 018 pins")
    pins = read_pins(PINS)
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "A")
    journal.data.update(
        batch=source[0]["batch"], pins=pins, runner=digest(Path(__file__)), serviceStarted=False
    )
    journal.data["groups"]["A"] = dict(run=proof["run"], web=proof["frontendSha256"])
    journal.phase = "prepare"
    journal.save("running")
    with TemporaryDirectory(dir=folder) as private:
        src, dist = setup_web(Path(private) / "lab", matrix, pins, target, "A")
        for key in journal.keys:
            _, name, engine, _ = key
            journal.phase = "browser"
            journal.emit(key, "started")
            require(manifest(dist)["sha256"] == proof["frontendSha256"], "Stale Web")
            pattern = "^(?:" + "|".join(map(re.escape, SUITES[name])) + ")$"
            path = f"frontend/tests/workspace/{name}.mjs"
            cmd = ["node", "--test", "--test-concurrency=1", "--test-name-pattern=" + pattern, path]
            result = run_browser(src, browsers, folder, engine, name, cmd)
            log = folder / (name + ".log")
            fields = dict(exit=result.returncode, logSha256=digest(log), script=digest(src / path))
            try:
                counts = outcome(name, log.read_text(), result.returncode)
            except ValueError:
                journal.emit(key, "invalid-report", **fields)
            else:
                journal.emit(key, "failed" if result.returncode else "passed", **fields, tap=counts)
        require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed Web")


def run(matrix, folder, browsers):
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use an unprivileged Linux venv",
    )
    require(
        folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix),
        "Use a fresh .local subfolder",
    )
    os.umask(0o077)
    folder.mkdir(mode=0o700)
    journal = Journal(folder, [("A", name, "chromium", "mixed") for name in SUITES])
    with interruptible():
        try:
            execute(matrix, folder, browsers, journal)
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
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    sys.exit(
        run(args.matrix.resolve(strict=True), args.output.absolute(), args.browsers.resolve(strict=True))
    )
