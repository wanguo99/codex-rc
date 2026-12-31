"""INT-062/063. Run the existing isolated terminal and send-race controls on the pinned 018 Web."""

import argparse
from hashlib import sha256
from importlib.metadata import version
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from browser_shutdown import stage
from engineering_018 import BASE, MATRIX
from evidence import checked_group, context
from paired import ENGINES
from preflight_probe import BROWSER, CASE, SCRIPT, expected, fixtures, verify_assets
from priority_018 import PINS, PINS_SHA
from replay import Journal, interruptible
from scripts.build.common import digest
import upload_controls_recheck as controls
from verify_matrix import checked
from web_lab import run_browser

ROSTER = controls.WEB + "access-terminal.test.mjs"
HELPER = controls.WEB + "terminal-roster.mjs"
TITLES = [
    *(
        "W23-005,014,059,060 retire a pane without ending a remote instance on " + name
        for name in ("restricted", "epoch", "revoked", "logout")
    ),
    *(f"W23-014 · an old H045 arrives {order} the revocation response" for order in ("before", "after")),
    "W23-014 · a stale H045 cannot satisfy a missing read or strand the close listener",
]


def inputs():
    require(digest(PINS) == PINS_SHA and digest(BASE / "matrix.json") == MATRIX, "Wrong 018 inputs")
    pins = read_pins(PINS)
    public = checked(BASE / "matrix.json")
    require(pins == {k: v["commit"] for k, v in public["branches"].items()}, "Wrong 018 pins")
    files = expected(pins)
    for path in (ROSTER, HELPER):
        files[path] = sha256(git(ROOT, "show", pins[FE] + ":" + path)).hexdigest()
    return public, pins, files


def jobs(group):
    return [
        *((group, "roster", engine, "workspace") for engine in ENGINES),
        *((group, choice, "chromium", "python") for choice in controls.RECEIPT),
    ]


def label(key):
    return "-".join(key[1:3])


def script_pair(js, py, case):
    new_js, new_py = controls.scripts(js, py, case) if case in controls.RECEIPT else (js, py)
    hashes = {BROWSER: sha256(new_js.encode()).hexdigest(), SCRIPT: sha256(new_py.encode()).hexdigest()}
    return new_js, new_py, hashes


def parse(case, code, text, js):
    require(case in ("roster", *controls.RECEIPT), "Unknown case")
    require(type(code) is int and code == int(case in ("wrong", "duplicate")), "Unexpected fixture exit")
    result = controls.evaluate(case, code, text, js)
    if case == "roster":
        titles = re.findall(r"^ok (\d+) - (.+)$", text, re.M)
        require(
            titles == [(str(i), name) for i, name in enumerate(TITLES, 1)]
            and re.findall(r"^1\.\.(\d+)$", text, re.M) == ["7"],
            "Incomplete terminal roster",
        )
        result["responses"] = controls.roster(text)
    return result


def command(case):
    if case == "roster":
        return ["node", "--test", "--test-concurrency=1", "--test-name-pattern=" + controls.ROSTER, ROSTER]
    return [
        "/usr/bin/env",
        "RC_TEST_FRONTEND=rust-frontend",
        "WEB_VARIANT=rust-frontend",
        "PYTHONPATH=backend:tests",
        sys.executable,
        "-B",
        "-W",
        "error",
        SCRIPT,
        CASE,
    ]


def execute(matrix, folder, browsers, journal):
    group = journal.keys[0][0]
    public, pins, files = inputs()
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, group)
    require(public["batch"] == source[0]["batch"] and proof == public["groups"][group], "Wrong 018 Web")
    journal.data.update(batch=public["batch"], pins=pins, files=files, runner=digest(Path(__file__)))
    journal.data["groups"][group] = {k: proof[k] for k in ("run", "frontendSha256", "binarySha256")}
    journal.phase = "prepare"
    journal.save("running")
    with TemporaryDirectory(dir=folder) as tmp:
        src = stage(Path(tmp), target, matrix, pins)
        fixtures(src, files)
        journal.data["runtime"] = {
            "playwright": checked(src / "rust-frontend/node_modules/playwright/package.json")["version"],
            **{k: version(k) for k in ("uvicorn", "websockets")},
        }
        originals = [(src / p).read_text() for p in (BROWSER, SCRIPT)]
        journal.phase = "probe"
        journal.save("running")
        for key in journal.keys:
            _, case, engine, _ = key
            journal.emit(key, "started")
            js, py, hashes = script_pair(*originals, case)
            if case in controls.RECEIPT:
                (src / BROWSER).write_text(js)
                (src / SCRIPT).write_text(py)
            fixtures(src, files | hashes)
            verify_assets(src, proof)
            code = run_browser(src, browsers, folder, engine, label(key), command(case)).returncode
            fixtures(src, files | hashes)
            verify_assets(src, proof)
            log = folder / (label(key) + ".log")
            details = dict(exit=code, log=digest(log), drivers=hashes)
            try:
                details["checks"] = parse(case, code, log.read_text(), js)
                state = "passed"
            except (ValueError, IndexError, AssertionError, KeyError, TypeError) as error:
                state = "failed"
                details.update(review=type(error).__name__)
            journal.emit(key, state, **details)
            print(group, label(key), code, state, flush=True)


def run(matrix, folder, browsers, group):
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use an unprivileged Linux lab venv",
    )
    require(
        folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not any(folder.is_relative_to(p) for p in (matrix, browsers, Path(sys.prefix))),
        "Private output required",
    )
    os.umask(0o077)
    folder.mkdir(mode=0o700)
    journal = Journal(folder, jobs(group))
    with interruptible():
        try:
            execute(matrix, folder, browsers, journal)
        except BaseException as error:
            journal.data["exception"] = type(error).__name__
            journal.failed = True
            journal.finish(isinstance(error, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("B", "D"))
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    sys.exit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            args.browsers.resolve(strict=True),
            args.group,
        )
    )
