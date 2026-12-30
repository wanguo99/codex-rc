"""Run the 012 navigation and mobile gesture fixtures in an isolated browser context."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

from batch import FE, ROOT, require
from engineering import tap
from evidence import checked_group, context
from frontend_increment import reviewed
from paired import ENGINES
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser, setup_web

FIXTURES = {
    "http-transport.mjs": "ee475969fb149f579ed6757deec19c17ff65431bc963b75062a402255933a339",
    "http-workspace.mjs": "e8600f62d640c364742c0981b1d9ae8ed61b8ea2bf4484be99bdace054f1a412",
    "recovery-frame.mjs": "51fea54150e91ae512a1866624b238798fa1cf2a5ecf04727c8368e611193ce2",
    "fe13/plan-gesture.test.mjs": "d306b9c4607bf340d8dddc87720546250a25d807326519f1e77b4f197b15ad73",
}


def projection(matrix, group):
    pins, book = reviewed("012")
    require(group in book["groups"], "Expected a 012 group")
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, group)
    require(source[0]["batch"] == book["batch"] and proof == book["groups"][group], "Changed group")
    return target, proof, pins, book, source


def environment(dest, matrix):
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use the private venv")
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    require(
        dest == dest.resolve()
        and not any(dest.is_relative_to(k) for k in (ROOT, matrix, browsers, sys.prefix)),
        "Private paths only",
    )
    return browsers


def counts(text, code, runtime):
    stats = tap(text, failed=bool(code))
    cases = re.findall(r"^(?:not )?ok (\d+) - (.+)$", text, re.M)
    require([int(i) for i, _ in cases] == list(range(1, stats["tests"] + 1)), "Incomplete TAP")
    require(stats["skipped"] == stats["todo"] == 0, "Skipped fixture")
    if runtime != "node":
        kind = "Chromium touch" if runtime == "chromium" else "DOM touch"
        require(
            [n for _, n in cases]
            == [
                f"W07-428 W19-621/636/651/658 plan swipe hit testing and return, {kind}, terminal {option}"
                for option in ("false", "true")
            ],
            "Gesture coverage",
        )
        stats["input"] = kind
    return stats


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    matrix, dest = args.matrix.resolve(strict=True), args.output.absolute()
    browsers = environment(dest, matrix)
    target, proof, pins, book, _ = projection(matrix, "B")
    require(projection(matrix, "D")[1]["frontendSha256"] == proof["frontendSha256"], "Different D page")
    source, dist = setup_web(dest, matrix, pins, target, "B")
    tests = ["frontend/tests/" + f for f in FIXTURES]
    runs = []
    for runtime in ["node", *ENGINES]:
        require(
            all(digest(source / "frontend/tests" / f) == s for f, s in FIXTURES.items())
            and manifest(dist)["sha256"] == proof["frontendSha256"],
            "Changed inputs",
        )
        selected = tests[:-1] if runtime == "node" else tests[-1:]
        label = "recovery-" + runtime
        job = run_browser(
            source,
            browsers,
            dest,
            "chromium" if runtime == "node" else runtime,
            label,
            [
                "node",
                "--test",
                "--test-reporter=tap",
                "--test-concurrency=1",
                *selected,
            ],
        )
        log = dest / (label + ".log")
        row = counts(log.read_text(), job.returncode, runtime)
        print(label, row, flush=True)
        runs.append(
            dict(runtime=runtime, tests=selected, counts=row, exit=job.returncode, sha256=digest(log))
        )
    require(
        projection(matrix, "B")[1] == proof and manifest(dist)["sha256"] == proof["frontendSha256"],
        "Changed group",
    )
    report = dict(
        commit=pins[FE],
        batch=book["batch"],
        run=proof["run"],
        web=proof["frontendSha256"],
        scope="frontend-fixtures",
        tool=digest(Path(__file__)),
        fixtures=FIXTURES,
        runs=runs,
    )
    with (dest / "report.json").open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2), file=f)
    return int(any(row["exit"] for row in runs))


if __name__ == "__main__":
    sys.exit(main())
