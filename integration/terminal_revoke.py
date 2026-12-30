"""INT-062. Run only the unmodified 014 B mock workspace's revoked terminal case."""

import argparse
from hashlib import sha256
from pathlib import Path
import re

from batch import ROOT, git, require
from candidate_controls import bound
import check_014 as batch
from scripts.build.common import digest, read

HERE = Path(__file__).resolve().parent
FE = Path("frontend/tests")
SUITE = "fe13/access-terminal.test.mjs"
FIXTURE = "workspace/fixture.mjs"
SOURCES = {
    SUITE: "c07d5a7ea874a2ec9c49c96bfb5d8131db8bf90bba88984a8527c5e8ff318c19",
    FIXTURE: "6475abfe6d215100a034dda7e0474aa4082ab8fbb94b6ea4df5654e5c97ce8b7",
    "fixture-browser.mjs": "f524321a65b33f9ff3fe986e282dd23bead12f7556b4fef6eacad2e9250de518",
    "workspace/login.mjs": "853c859fd95f6d661eb256cc8ce8765dff304338708730dd52a8acfdda4d3a9d",
}
TITLE = "W23-005,014,059,060 retire a pane without ending a remote instance on revoked"
LOG = "d430d8d59a94a6f47846fd52b754716e52d65e34b052a560dbcca919cdc84b37"
REPORT = "e8c9a0d8b3060fd908ee47bf35f9487ab5fd7964e73f8298d39c8059e03f06c1"
LANE = "original"


def prior():
    path = batch.PUBLIC / "engineering-B-first.json"
    require(digest(path) == REPORT, "Review engineering receipt")
    info = read(path)
    _, pub = batch.public()
    front = info["suites"]["frontend"]
    require(
        info["group"] == "B"
        and info["matrix"] == pub["batch"]
        and info["sameBinary"] is True
        and all(info[k] == pub["groups"]["B"][k] for k in ("frontendSha256", "binarySha256", "frontendFiles"))
        and info["log"] == LOG
        and front["exit"] == 1
        and front["tap"]["fe13"]
        == {
            "tests": 382,
            "pass": 381,
            "fail": 1,
            "failedTests": [27],
            "cancelled": 0,
            "skipped": 0,
            "todo": 0,
        },
        "Different failed engineering build",
    )
    return dict(
        report=REPORT, log=LOG, run=info["run"], batch=info["batch"], tap=front["reports"]["fe13.tap"]
    )


def inspect_log(path):
    require(path == path.resolve() and path.is_file() and digest(path) == LOG, "Different FE13 log")
    text = path.read_text()
    parts = text.split("not ok 27 - " + TITLE + "\n")
    require(len(parts) == 2, "No unique failing test")
    block = parts[-1].split("\n  ...", 1)[0]
    require(
        all(
            q in block
            for q in (
                "access-terminal.test.mjs:93:18",
                "code: 'ERR_ASSERTION'",
                "expected: false",
                "actual: true",
                "operator: 'strictEqual'",
            )
        ),
        "Different assertion",
    )
    later = next(
        (line for line in parts[-1].splitlines() if line.startswith("# Error:") and TITLE in line), ""
    )
    require("AbortError" in later and "unhandledRejection" in later, "Different post-test event")


def original(key):
    data = git(ROOT, "show", f"{batch.BRANCH}:rust-{FE}/{key}")
    require(sha256(data).hexdigest() == SOURCES[key], "Review fixture")
    return data


def fingerprints():
    require(
        digest(HERE / "check_014.py") == "2ab72c9da186164ff0bfc97b91c728ed12ca69a56650e4dd7172e75a46e0318d",
        "Wrong launcher",
    )
    for name in SOURCES:
        original(name)
    return dict(
        **batch.fingerprints(), terminal=SOURCES, engineering=prior(), launcher=digest(Path(__file__))
    )


def binding(matrix):
    targets, meta = batch.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Wrong historical selection")
    return [f"B-{e}-original{i}" for e in batch.lab.ENGINES for i in range(1, 4)]


def command(engine, path):
    return engine, [
        "node",
        "--test",
        "--test-reporter=tap",
        "--test-concurrency=1",
        "--test-name-pattern=^" + re.escape(TITLE) + "$",
        str(FE / path),
    ]


def arguments(lane, label):
    require(label in profiles(lane), "Unknown original selection")
    return command(label.split("-")[1], SUITE)


def verify(src, meta, group):
    require(group == "B", "B workspace only")
    batch.lab.verify(src, meta, group)
    require(
        all(
            (src / FE / k).resolve() == src / FE / k and digest(src / FE / k) == v for k, v in SOURCES.items()
        ),
        "Fixture differs from the original",
    )


def cli(lane, selector):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--retry", nargs="+")
    p.set_defaults(lane=lane)
    args = p.parse_args()
    invoke = bound(
        batch.lab.run,
        **{key: selector[key] for key in ("arguments", "binding", "fingerprints", "profiles", "verify")},
    )
    return invoke(args)


if __name__ == "__main__":
    raise SystemExit(cli(LANE, globals()))
