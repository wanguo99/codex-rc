"""Retain the isolated FE13 duplicate-read assertion and re-run all ten related Web fixtures."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

from batch import FE, ROOT, require
from candidate_controls import sources
from engineering import tap
from evidence import checked_group, context
from frontend_increment import reviewed
from paired import ENGINES
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser, setup_web

ORIGINAL = "4a5ea4df03f41523b38bccf97736f7c28538731f0dc847827fd1af67789b4cf1"
UPLOAD = "frontend/tests/fe13/upload-catalog-race.test.mjs"
FRAME = "frontend/tests/pending-frames.mjs"
FIXTURES = {
    UPLOAD: "08d9a192712721522633c3819523bdc7b32a429f70b0687428fc6dee7e9659ab",
    FRAME: "5cdf011afe853acfd3d9f8fba164cd74b7f62f30adc664239eee716aafe67974",
}
TITLE = "W16-162/179/186/191 verify each destination without a catalog event · before"


def prior(log):
    require(digest(log) == ORIGINAL, "Wrong initial FE13 log")
    text = log.read_text()
    row = tap(text, failed=True)
    require(
        row["tests"] == 375 and row["failedTests"] == [319] and row["pass"] == 374, "Initial failure changed"
    )
    block = text.split("not ok 319 - " + TITLE + "\n")
    require(len(block) == 2, "Expected before case")
    message = block[-1].split("  ...\n", 1)[0]
    require("ERR_ASSERTION" in message and re.search(r"'GET',\s*\+\s*'GET'", message), "Unknown sequence")
    return dict(sha256=ORIGINAL, tests=row, expected=["GET"], observed=["GET", "GET"], case="before")


def counts(data, code, job):
    require(job in FIXTURES and code in (0, 1), "Unknown fixture or termination")
    result = tap(data, failed=bool(code))
    expected = 10
    require(
        result["tests"] == expected and result["pass"] + result["fail"] == expected,
        "Unexpected tests or skipped cases",
    )
    if job == UPLOAD:
        for n, label in enumerate(("before", "between", "other thread", "cancel"), 7):
            name = TITLE.removesuffix("before") + label
            require(
                len(re.findall(r"^(?:not )?ok " + str(n) + " - " + re.escape(name) + "$", data, re.M)) == 1,
                "Unexpected selector",
            )
    else:
        for n, key in enumerate(("teardown", "identity", "epoch", "target", "authorization", "catalog"), 5):
            name = "stop obsolete frame before dispatch on " + key
            require(
                len(re.findall(r"^(?:not )?ok " + str(n) + " - " + name + "$", data, re.M)) == 1,
                "Missing invalidation control",
            )
    return result


def projection(n, matrix):
    if n == "010":
        pins, receipt, src = sources(n, matrix)
    else:
        require(n == "011", "Unknown inputs")
        pins, receipt = reviewed(n)
        src = context(matrix, pins)
    target, proof = checked_group(matrix, src, "B")
    require(
        src[0]["batch"] == receipt["batch"] and target.is_dir() and proof == receipt["groups"]["B"],
        "Not this run",
    )
    return target, proof, pins, receipt


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("number", choices=("010", "011"))
    for name in ("matrix", "original", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use the private venv")
    initial = prior(a.original)
    b = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    dest = a.output.absolute()
    matrix = a.matrix.resolve(strict=True)
    require(
        dest == dest.resolve() and not any(dest.is_relative_to(k) for k in (ROOT, matrix, b, sys.prefix)),
        "Private paths only",
    )
    target, proof, pins, receipt = projection(a.number, matrix)
    source, dist = setup_web(dest, matrix, pins, target, "B")
    jobs = [(UPLOAD, e, i) for e in ENGINES for i in (1, 2, 3)]
    if a.number == "011":
        jobs.insert(0, (FRAME, "chromium", 1))
    runs = []
    for job, engine, i in jobs:
        require(
            digest(source / job) == FIXTURES[job] and manifest(dist)["sha256"] == proof["frontendSha256"],
            "Input changed",
        )
        label = ("frames" if job == FRAME else "upload") + "-" + engine + "-" + str(i)
        result = run_browser(
            source,
            b,
            dest,
            engine,
            label,
            ["node", "--test", "--test-reporter=tap", "--test-concurrency=1", job],
        )
        log = dest / (label + ".log")
        item = counts(log.read_text(), result.returncode, job)
        runs.append(
            dict(
                test=job,
                source=FIXTURES[job],
                attempt=i,
                engine=engine if job != FRAME else "node",
                exit=result.returncode,
                sha256=digest(log),
                counts=item,
            )
        )
        print(label, result.returncode, item["pass"], flush=True)
    require(projection(a.number, matrix) == (target, proof, pins, receipt), "Original inputs changed")
    require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed dist")
    report = dict(
        batch=receipt["batch"],
        commit=pins[FE],
        group="B",
        run=proof["run"],
        web=proof["frontendSha256"],
        initial010=initial,
        scope="mock",
        runtime=False,
        runs=runs,
        tool=digest(Path(__file__)),
    )
    with (dest / "report.json").open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2), file=f)
    return int(any(r["exit"] for r in runs))


if __name__ == "__main__":
    sys.exit(main())
