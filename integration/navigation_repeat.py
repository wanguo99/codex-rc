"""Repeat only failed 011 inputs. Preserve exit status when a traceback follows a JSON report."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import sys

from batch import require
from candidate_controls import bound
import navigation_pairs as original
from rollup import tls_files, verify
from scripts.build.common import digest


def payload(raw):
    lines = raw.splitlines()
    require(
        lines
        and lines[0].startswith(b"{")
        and lines[1:2] == [b"Traceback (most recent call last):"]
        and sum(x.startswith(b"{") for x in lines) == 1
        and lines[-1] == b"AssertionError: python runtime pair failed",
        "Unexpected diagnostic format",
    )
    return lines[0]


def failure(raw, row, web, build):
    require(row["exit"] == 1 and not row["passed"], "Expected a failed attempt")
    encoded = payload(raw)
    data = json.loads(encoded)
    case, engine, view = [row[k] for k in ("case", "engine", "view")]
    obs = original.summarize(data, row["exit"], engine, "B", case, build["frontendFiles"], view)
    full = dict(group="B", case=case, view=view, engine=engine, batch=row["batch"], run=row["run"], **obs)
    result = verify(full, encoded, web, row["batch"], build)
    require(result["assets"] and not result["passed"] and data.get("failed"), "No failed browser report")
    if case == "upload-late-overflow":
        require((data["case"], data["action"]) == ("late", "overflow"), "Wrong route")
        files = data["files"]
        require(
            set(files) == {"original", "replacement", "extra", "turns", "complete"}
            and all(type(v) is int and 0 <= v <= 4 for v in files.values()),
            "Wrong counters",
        )
        result["files"] = files
    return dict(**result, log=row["log"])


def inspect(folder, binding, web, build, expected):
    results = {}
    for key, row in original.read(folder, build, binding, web):
        require(key in expected and key not in results, "Wrong inputs")
        if not row["passed"] and not row["assets"]:
            log = folder / ("-".join(key) + ".log")
            row = failure(log.read_bytes(), row, web, build)
        results[key] = row
    require(expected == set(results) and results, "Missing retry")
    return results


def main():
    os.umask(0o077)
    require(sys.prefix != sys.base_prefix and os.geteuid() and __debug__, "Use a private venv")
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "first", "folder"):
        p.add_argument(name, type=Path)
    p.add_argument("--publish", type=Path)
    a = p.parse_args()
    _, target, build, binding = original.sources(a.matrix.resolve(strict=True))
    web = tls_files(target / "frontend/dist")
    all_jobs = set(product(original.CASES, original.ENGINES, original.VIEWS))
    first = inspect(a.first.resolve(strict=True), binding, web, build, all_jobs)
    failed = [key for key, row in first.items() if not row["passed"]]
    print("first", len(first), len(failed), flush=True)
    require(failed, "No failures")
    if not a.publish:
        a.cases, a.engines, a.views = original.CASES, original.ENGINES, original.VIEWS
        return bound(original.run, product=lambda *_: iter(failed))(a)
    retry = inspect(a.folder.resolve(strict=True), binding, web, build, set(failed))
    print("repeat", len(retry), sum(not row["passed"] for row in retry.values()))
    report = dict(
        **binding, reviewer=digest(Path(__file__)), attempts=[list(first.values()), list(retry.values())]
    )
    with a.publish.open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2), file=f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
