"""Verify a complete, disjoint partition of the FE11 history and workspace runs.

Supply only first attempts, grouped by engine. Replays belong in fe11_browser
and never replace failures here. The six original suites supply the ordered
module and title commitments. A non-green audit exits nonzero after writing.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from fe11_browser import recipe, verify_commit
from fe11_browser_audit import (
    ENGINES,
    SIXTH,
    SUITES,
    checksum,
    failure,
    ordered,
    reference,
    source_sites,
    tap,
    verify_titles,
    write,
)
from matrix import require
from run_browser import digest, log_digests

SEVEN = "b0d28770005b7a04d531484ca880cb068217c9d2"
EIGHT = "0f7d36abaeb9396d601aa7a9a6b046bb763d4f23"
ADDED = {
    "W18-587/590/594/596/603-605: mobile dock lift, list clearance and keyboard anchor",
    "preferences: a response beyond five seconds still applies without blocking the list",
}


def validate_modules(parts, expected):
    files = [name for part in parts for name in part]
    require(len(set(files)) == len(files), "Repeated module or replay")
    require(set(expected) == set(files), "Missing or unknown test module")


def inspect(lab, meta, expected):
    require(not (lab / "partial.json").exists(), "Replayed run")
    require(meta.get("seconds", 0) > 0 and meta["jobs"] == 2, "Invalid test run")
    require(
        not any(meta.get(k) for k in ("owner", "priority", "engineOverride", "originalReviews")), "Filtered"
    )
    require(all(meta[k] == v for k, v in expected.items()), "Changed runner or frontend")
    require((lab / "snapshot").read_text() == meta["snapshot"], "Snapshot mismatch")
    for k, folder in (("frontend", "run/frontend"), ("tools", "tools"), ("tests", "tests")):
        require(digest(lab / folder) == meta[k], "Changed " + k)
    logs = meta["logs"]
    require(
        log_digests(lab) == logs and {"output.log", "assertions.jsonl", "observed.txt"} <= logs.keys(),
        "Changed or missing logs",
    )
    rows, totals = tap((lab / "output.log").read_text())
    require(meta["exitCode"] == int(bool(totals["fail"])), "TAP exit mismatch")
    for row in rows:
        row["run"] = logs["output.log"]
    return rows, dict(
        tap=totals,
        files=meta["files"],
        logs=logs,
        seconds=meta["seconds"],
        manifest=checksum((lab / "run.json").read_text()),
    )


def group(frontend, revision, suite, engine, parts, original):
    history = suite == "history"
    require(parts, f"Missing {suite} {engine}")
    first = parts[0][0]
    folder = first / "tests"
    if history:
        files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.test.mjs"))
    else:
        from fe11_browser_audit import registry

        files, _ = registry(first, {"suite": suite, "jobs": 2, "files": list_workspace(first)})
    require(ordered(files) == original["filesSha256"], "Changed registered module list")
    validate_modules([meta["files"] for _, meta in parts], files)
    expected = recipe(frontend.resolve(), True, history, engine)
    all_rows = []
    inputs = []
    for lab, meta in sorted(parts, key=lambda pair: pair[1]["files"]):
        require(digest(lab / "original") == original["originalDigest"], "Changed API or event contract")
        rows, info = inspect(lab, meta, expected)
        inputs.append(info)
        all_rows.extend(rows)
    titles = [r["title"] for r in all_rows]
    sites = source_sites(first, titles, files)
    owners = {info["logs"]["output.log"]: set(info["files"]) for info in inputs}
    require(len(owners) == len(inputs), "Duplicate log")
    for row, site in zip(all_rows, sites, strict=True):
        require(site["entry"] in owners[row["run"]], "Unselected test")
        row.update(site)
        if row["status"] == "fail":
            row.update(failure(row.pop("block"), row["registration"]))
    # Node orders the file arguments lexically, preserving declaration order inside each module.
    all_rows.sort(key=lambda r: r["entry"])
    titles = [r["title"] for r in all_rows]
    verify_titles(titles, original["titlesSha256"], set() if history else ADDED)
    totals = Counter(r["status"] for r in all_rows)
    return [
        dict(
            record="suite",
            revision=revision,
            suite=suite,
            engine=engine,
            snapshot=expected["snapshot"],
            titles=ordered(titles),
            totals=totals,
            inputs=inputs,
        ),
        *(
            dict(record="exception", suite=suite, engine=engine, position=i, **r)
            for i, r in enumerate(all_rows, 1)
            if r["status"] != "pass"
        ),
    ]


def list_workspace(lab):
    import re

    source = (lab / "run/frontend/tests/workspace-domains.mjs").read_text()
    return re.findall(r"^import '\./(workspace/[\w-]+\.mjs)'$", source, re.M)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--frontend", type=Path, required=True)
    cli.add_argument("--commit", choices=(SEVEN, EIGHT), required=True)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("labs", nargs="+", type=Path)
    args = cli.parse_args()
    verify_commit(args.frontend, args.commit)
    batches = defaultdict(list)
    for lab in args.labs:
        meta = json.loads((lab / "run.json").read_bytes())
        batches[meta["suite"], meta["engine"]].append((lab, meta))
    baseline = reference(SIXTH)
    records = []
    for s in SUITES:
        for engine in ENGINES:
            result = group(
                args.frontend, args.commit, s, engine, batches.pop((s, engine), []), baseline[s, engine][0]
            )
            print(s, engine, result[0]["totals"], flush=True)
            records.extend(result)
    require(not batches, "Unexpected suites")
    require(not args.output.exists(), "Choose a fresh audit output")
    write(args.output, records)
    return int(any(r["record"] == "exception" for r in records))


if __name__ == "__main__":
    raise SystemExit(main())
