"""Replay the unmodified 020 reading tests on separately attested B and D resources."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import ROOT, FE, read_pins, require
from browser_shutdown import stage
from engineering import tap
from evidence import checked_group, context
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

TEST = "rust-frontend/tests/fe13/notification-tail.test.mjs"
HASH = "6e269a6984bd94fc530af1c566fcad76d4179b8ee1581d7206f53b0b0c440be0"
ENGINES = ("chromium", "firefox", "webkit")
CANDIDATES = {"019": "ff23fea8d6d2488abcb3e72a2455af0f", "020": "cda4dd671ada4b799e89c3216c15704a"}
NAMES = [
    *[
        f"W12-147/148 W14-004/008: collapsed approval leaves the last controls reachable at {size}"
        for size in ("761×840", "1024×600", "1280×800", "320×450", "390×844", "640×360", "844×390")
    ],
    "W12-147: a collapsed prompt does not move the desktop reader away from older messages",
    *[
        f"W12-140/143/147/148: long reply scrub and both jumps avoid a collapsed approval at {size}"
        for size in ("320×392", "761×392", "320×450", "640×360", "761×460", "1024×480")
    ],
]


def pins(number):
    return read_pins(ROOT / f"integration/batches/{number}.json")


def decode(log, code):
    titles = re.findall(r"^(?:not )?ok ([0-9]+) - (.+)$", log, re.M)
    require(titles == [(str(i), name) for i, name in enumerate(NAMES, 1)], "Missing or changed reading check")
    stats = tap(log, failed=bool(code))
    require(
        stats["tests"] == len(NAMES) and not any(stats[k] for k in ("skipped", "cancelled", "todo")),
        "Partial run",
    )
    return stats


def run(number, matrix, output, group):
    os.umask(0o077)
    matrix = matrix.resolve(strict=True)
    output = output.absolute()
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix)
        and output.parent.stat().st_mode & 0o077 == 0,
        "Private workspace and venv required",
    )
    version = pins(number)
    source = context(matrix, version)
    target, proof = checked_group(matrix, source, group)
    require(source[0]["batch"] == CANDIDATES[number], "Wrong matrix")
    output.mkdir()
    identity = dict(
        attempt=uuid4().hex,
        candidate=number,
        batch=source[0]["batch"],
        group=group,
        run=proof["run"],
        web=proof["frontendSha256"],
        product=version[FE],
        fixture=pins("020")[FE],
        driver=digest(Path(__file__)),
        script=HASH,
    )
    (output / "inputs.json").write_text(json.dumps(dict(identity, engines=ENGINES, tests=NAMES)))
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    failed = False
    with (output / "results.jsonl").open("x") as f, TemporaryDirectory(dir=output) as temp:
        # The 020 fixture and its dependencies are identical for every input, even the 019 control.
        src = stage(Path(temp), target, matrix, pins("020"))
        require(digest(src / TEST) == HASH, "Unknown reading probe")
        for engine in ENGINES:
            require(manifest(src / "rust-frontend/dist")["sha256"] == identity["web"], "Mismatched dist")
            code = run_browser(
                src,
                browsers,
                output,
                engine,
                engine,
                ["node", "--test", "--test-reporter=tap", "--test-concurrency=1", TEST],
            ).returncode
            log = output / (engine + ".log")
            row = dict(identity, engine=engine, log=digest(log), exit=code)
            try:
                row.update(state="failed" if code else "passed", stats=decode(log.read_text(), code))
            except ValueError:
                row.update(state="invalid-report")
            print(json.dumps(row, separators=(",", ":")), file=f, flush=True)
            print(number, group, engine, row["state"], row.get("stats"), flush=True)
            failed |= row["state"] != "passed"
    return int(failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("number", choices=CANDIDATES)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("group", choices=("B", "D"))
    arg = cli.parse_args()
    raise SystemExit(run(arg.number, arg.matrix, arg.output, arg.group))
