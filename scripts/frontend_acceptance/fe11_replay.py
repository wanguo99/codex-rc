"""Run each distinct archived FE10 input and engine with its original oracle.

The result is a strict replay status, including explicit rejection scenarios.
A successful rejection is never proof that the corresponding write succeeded.
Keep the per-case files private. Never publish browser stderr or state dumps.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import tempfile
import time

from matrix import ROOT, require
from pair_evidence import ENGINES, PAIRED_STAGES, SERVICES, read_reports, resources
from run_pairs import exercise, select


def jobs():
    """Select the last recorded oracle for each scenario without dropping its history."""
    latest = {}
    for paths in PAIRED_STAGES.values():
        for path in reversed(paths):
            for job in select(read_reports(path)):
                case, engine, _ = job
                latest[case, engine] = job
    return list(latest.values())


def choose(available, args):
    require(args.start >= 0 and (args.limit is None or args.limit > 0), "Invalid job range")
    selected = [
        job
        for job in available
        if job[0].backend == args.backend
        and (not args.entries or job[0].entry in args.entries)
        and (not args.engine or job[1] == args.engine)
    ][args.start :][: args.limit]
    require(selected, "No selected jobs")
    return selected


def run(pool_jobs, folder, binary, assets, workers):
    def perform(job):
        now = time.monotonic()
        name, status = exercise(job, folder, binary, assets)
        return dict(name=name, status=status, elapsed=round(time.monotonic() - now, 3))

    failed = 0
    started = time.monotonic()
    with (
        (folder / "results.jsonl").open("x") as report,
        ThreadPoolExecutor(max_workers=workers) as pool,
    ):
        for index, future in enumerate(as_completed([pool.submit(perform, j) for j in pool_jobs]), 1):
            row = future.result()
            print(json.dumps(row), file=report, flush=True)
            if row["status"] != "pass":
                failed += 1
                print(row["name"], row["status"], flush=True)
            if index % 50 == 0:
                print(index, failed, round(time.monotonic() - started), flush=True)
    print(len(pool_jobs), failed, round(time.monotonic() - started), flush=True)
    return int(bool(failed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=SERVICES, required=True)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--entries", nargs="+")
    parser.add_argument("--engine", choices=ENGINES)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    selected = choose(jobs(), args)
    if args.list:
        for case, engine, _ in selected:
            print(case.name + "-" + engine)
        return 0
    require(__debug__ and os.geteuid() != 0 and 1 <= args.jobs <= 10, "Invalid execution settings")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    require((binary is not None) == (args.backend == "rust"), "Backend mismatch")
    assets = resources(ROOT / "frontend/dist")
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="fe11-" + args.backend + "-", dir=local))
    print(folder.relative_to(ROOT), len(selected), assets["manifestSha256"], flush=True)
    status = run(selected, folder, binary, assets, args.jobs)
    require(assets == resources(ROOT / "frontend/dist"), "Assets changed")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
