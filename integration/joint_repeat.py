"""Repeat missing first-round 010 inputs once per suite. Keep each independent client prelude."""

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import sys

from batch import ROOT, require
from candidate_series import joint_sources
from evidence import checked_group
import joint
from rollup import collect, identity, tls_files
from scripts.build.common import digest

BOOK = ROOT / "docs/acceptance/010"
PREVIOUS = {
    "blank": ("blank-repeat", "010-blank-replay"),
    "draft-loss": ("prompt-replay", "010-prompt-replay"),
}


def records(file):
    rows = list(map(json.loads, file.read_bytes().splitlines()))
    require(len(rows) == len(set(map(identity, rows))), "Duplicate attempts")
    return rows


def schedule(name, suite, failed, existing):
    """Combine only identical case lists and views, never execute a passing business case again."""
    require(failed <= suite.scope() and existing <= suite.scope(), "Out-of-scope input")
    needed = failed - existing
    jobs = []
    for g in suite.groups:
        matching = defaultdict(list)
        for engine in suite.engines:
            for view in suite.views:
                cases = tuple(c for c in suite.cases if (g, c, engine, view) in needed and c != "clients")
                if cases or (g, "clients", engine, view) in needed:
                    matching[engine, cases].append(view)
        tasks = defaultdict(list)
        for (engine, cases), views in matching.items():
            tasks[cases, tuple(views)].append(engine)
        for i, ((cases, views), engines) in enumerate(tasks.items(), 1):
            job = joint.Inputs(" ".join(cases), g, tuple(engines), views)
            jobs.append((name + "-" + str(i), job))
    counters = Counter(key for _, job in jobs for key in job.scope())
    require(
        needed <= set(counters)
        and all(n == 1 and (k in needed or k[1] == "clients") for k, n in counters.items()),
        "Wrong retry coverage",
    )
    return jobs


def verify(work, name, suite, batch, builds):
    file = BOOK / (name + ".jsonl")
    initial = records(file)
    folders = [work / "joint-010" / (name + "-" + g) for g in suite.groups]
    require(collect(folders, suite.scope(), batch, builds) == initial, "Changed first attempts")
    previous = []
    sources = {file.name: digest(file)}
    if name in PREVIOUS:
        key, folder = PREVIOUS[name]
        old = BOOK / (key + ".jsonl")
        previous = records(old)
        require(
            collect([work / folder], set(map(identity, previous)), batch, builds) == previous,
            "Changed retries",
        )
        sources[old.name] = digest(old)
    failed = {identity(r) for r in initial if not r["passed"]}
    jobs = schedule(name, suite, failed, set(map(identity, previous)))
    return initial, previous, jobs, sources


def review(initial, previous, new):
    lookup = {identity(r): (i, r) for i, r in enumerate(initial, 1)}
    require(len(lookup) == len(initial) and lookup, "Missing or duplicate first attempts")
    first_failed = {k for k, (_, r) in lookup.items() if not r["passed"]}
    outcomes = {}
    controls = []
    for origin, rows in (("prior", previous), ("repeat", new)):
        require(len({identity(r) for r in rows}) == len(rows), "Duplicate input in one run")
        for i, row in enumerate(rows, 1):
            key = identity(row)
            require(key in lookup, "Unexpected case")
            original, first = lookup[key]
            require(first["batch"] == row["batch"] and first["run"] == row["run"], "Different batch")
            if key not in first_failed or key in outcomes:
                require(key[1] == "clients" or origin == "prior", "Repeated business observation")
                controls.append(dict(source=origin, line=i, key=key, passed=row["passed"]))
                continue
            outcomes[key] = dict(first=original, key=key, source=origin, line=i, passed=row["passed"])
    require(set(outcomes) == first_failed, "Missing retry")
    return dict(compared=sorted(outcomes.values(), key=lambda x: x["first"]), extra=controls)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("matrix", "work", "private"):
        p.add_argument(k, type=Path)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument("--group", choices=list("ABCD"))
    action.add_argument("--publish", type=Path)
    action.add_argument("--list", action="store_true")
    p.add_argument("suites", nargs="+", choices=tuple(joint.SUITES))
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = p.parse_args()
    matrix = args.matrix.resolve(strict=True)
    work = args.work.resolve(strict=True)
    require(not work.is_relative_to(ROOT), "Separate private inputs")
    pins, batch, source = joint_sources("010", matrix)
    builds = {}
    for g in "ABCD":
        target, proof = checked_group(matrix, source, g)
        builds[g] = (proof, tls_files(target / "frontend/dist"))
    jobs = []
    for name, suite in joint.selection(args.suites):
        first, previous, plans, files = verify(work, name, suite, batch, builds)
        if args.publish:
            folder = args.private.resolve(strict=True)
            new = []
            for key, job in plans:
                new.extend(collect([folder / (key + "-" + job.groups)], job.scope(), batch, builds))
            checked = review(first, previous, new)
            data = dict(
                batch=batch, tool=digest(Path(__file__)), sources=files, suite=name, repeat=new, **checked
            )
            args.publish.mkdir(exist_ok=True)
            with (args.publish / (name + ".json")).open("x") as f:
                print(json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2), file=f)
            print(
                name,
                len(checked["compared"]),
                sum(not v["passed"] for v in checked["compared"]),
                len(checked["extra"]),
            )
        elif args.list:
            print(name, dict(Counter(j.groups for _, j in plans for key in j.scope())), flush=True)
        else:
            jobs.extend((key, j) for key, j in plans if j.groups == args.group)
    if jobs:
        return joint.execute(args, jobs, pins)
    return 0


if __name__ == "__main__":
    sys.exit(main())
