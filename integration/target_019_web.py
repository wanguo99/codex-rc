"""019 original Web. Keep real browser timers, mocked transports and domain tests distinct."""

import argparse
from itertools import product
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins, require
from candidate_controls import bound
from evidence import checked_group, context
import priority_018_web
from replay import Journal, interruptible
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import web_lab

PINS = ROOT / "integration/batches/019.json"
PINS_SHA = "ce0a12bf57504a7869d82be6422b74775e35dd3c741e11a790af4fcbef36635f"
WEB = {
    "catalog-paging": [
        "catalog: refresh preserves a single explicitly requested continuation",
        "INT-003: a timed out page can retry the same cursor, a delayed success never duplicates rows",
        "INT-003: keep existing rows after an unavailable target and clear the error on manual retry",
    ],
    "task-progress": [
        "task progress: a successful quiet goal read clears only a read failure, preserving an identical action failure",
    ],
    "account-recovery": [
        "INT-031: a missing session flag blocks entry, retries online once and never replays an invitation",
        *(
            f"INT-030: {action} timeout clears secrets and does not repeat the write"
            for action in ("invite", "recover", "register")
        ),
        "INT-031: rate limiting keeps entry covered and does not start a retry loop",
        "INT-031: a covered workspace waits for a manual read after one online retry",
    ],
}
DOMAIN = {
    "session-list-store": [
        "INT-003: a revision refresh keeps the original explicit page deadline, not a new 12 s window"
    ],
    "auth-coordinator": [
        "INT-031: a failed identity read blocks polling without losing the expected binding"
    ],
}
SUITES = WEB | DOMAIN
outcome = bound(priority_018_web.outcome, SUITES=SUITES)


def inputs(engines):
    require(
        engines and len(set(engines)) == len(engines) and set(engines) <= set(web_lab.ENGINES),
        "Duplicate or unknown engine",
    )
    cases = [("A", name, "node", "domain") for name in DOMAIN]
    return cases + [("A", name, engine, "mixed") for engine, name in product(engines, WEB)]


def command(name):
    path = "frontend/tests/" + ("workspace/" if name in WEB else "") + name + ".mjs"
    args = ["node"]
    if name == "auth-coordinator":
        args.append("--experimental-strip-types")
    pattern = "^(?:" + "|".join(map(re.escape, SUITES[name])) + ")$"
    return [*args, "--test", "--test-concurrency=1", "--test-name-pattern=" + pattern, path]


def execute(matrix, folder, browsers, journal):
    require(digest(PINS) == PINS_SHA, "Wrong 019 pins")
    pins = read_pins(PINS)
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "A")
    journal.data.update(
        pins=pins, batch=source[0]["batch"], runner=digest(Path(__file__)), serviceStarted=False
    )
    journal.data["groups"]["A"] = dict(run=proof["run"], web=proof["frontendSha256"])
    journal.phase = "prepare"
    journal.save("running")
    with TemporaryDirectory(dir=folder) as private:
        src, dist = web_lab.setup_web(Path(private) / "lab", matrix, pins, target, "A")
        for key in journal.keys:
            _, name, engine, mode = key
            journal.phase = "browser" if mode == "mixed" else "domain"
            journal.emit(key, "started")
            require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed candidate")
            cmd = command(name)
            label = name + "-" + engine
            run = web_lab.run_browser(src, browsers, folder, engine, label, cmd)
            log = folder / (label + ".log")
            fields = dict(exit=run.returncode, logSha256=digest(log), script=digest(src / cmd[-1]))
            try:
                counts = outcome(name, log.read_text(), run.returncode)
            except ValueError:
                journal.emit(key, "invalid-report", **fields)
            else:
                journal.emit(key, "failed" if run.returncode else "passed", tap=counts, **fields)
            print(label, run.returncode, flush=True)
        require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed candidate")


def run(matrix, folder, browsers, engines):
    require(
        os.geteuid() and __debug__ and sys.prefix != sys.base_prefix and sys.platform == "linux",
        "Use a non-root Linux venv",
    )
    require(
        folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix),
        "Use a fresh .local folder",
    )
    keys = inputs(engines)
    os.umask(0o077)
    folder.mkdir(mode=0o700)
    journal = Journal(folder, keys)
    with interruptible():
        try:
            execute(matrix, folder, browsers, journal)
        except BaseException as exc:
            journal.data["exception"] = type(exc).__name__
            journal.failed = True
            journal.finish(isinstance(exc, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--engines", nargs="+", choices=web_lab.ENGINES, default=list(web_lab.ENGINES))
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    sys.exit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            args.browsers.resolve(strict=True),
            args.engines,
        )
    )
