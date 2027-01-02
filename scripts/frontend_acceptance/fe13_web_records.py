"""Publish FE13 Web batch digests and TAP exceptions. Batch hits are not W failures.

Use --commit SHA --evidence-dir DIR --a AUDIT_A --b AUDIT_B --out NEW.jsonl.
Use --check FILE instead of --out for public checks. Include both audit directories
to reproduce the projection from fe13_coverage.publish without running a fixture.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

from fe11_snapshot import encoded
import fe13_coverage as web
import fe13_evidence as evidence
import fe13_observations as observations
from fe13_replay import ERRORS, sha
from matrix import ROOT, index, require
from pair_evidence import read_reports


def decode(data):
    return json.loads(data, object_pairs_hook=evidence.unique_object)


def audit(directory):
    """Read only the existing reconcile outputs. Never follow a lab name or a log path."""
    report = decode((directory / "summary.json").read_bytes())
    compact = directory / "compact.json"
    if compact.exists():
        require(web.compact(report) == decode(compact.read_bytes()), "Different compact audit")
    links = {}
    for engine in evidence.CORES:
        data = (directory / (engine + ".jsonl")).read_bytes()
        require(sha(data) == report["sha256"][engine], "Different runtime audit")
        links[engine] = [decode(line) for line in data.splitlines()]
    return report, links


def tap(row):
    """Keep only the TAP ordinal, status and original output line for exceptions."""
    tests = row["tests"]
    require(type(tests) is int and tests >= 0 and isinstance(row["exceptions"], list), "Invalid test total")
    counts = Counter()
    last = previous = 0
    for triple in row["exceptions"]:
        require(isinstance(triple, list) and len(triple) == 3, "Invalid TAP fields")
        number, status, line = triple
        require(
            type(number) is type(line) is int
            and last < number <= tests
            # TAP has a header and each subtest has a title, a result and a closing marker.
            and line - previous >= 3 * (number - last)
            and status in ("fail", "skip"),
            "Invalid TAP result",
        )
        last, previous = number, line
        counts[status] += 1
    state = "failed" if counts["fail"] else "skipped" if counts["skip"] else "complete"
    require(row["state"] == state or (not tests and row["state"] == "failed"), "Inconsistent TAP state")
    return {
        "tests": tests,
        "suites": 0,
        "fail": counts["fail"],
        "skipped": counts["skip"],
        "cancelled": 0,
        "todo": 0,
        "pass": tests - sum(counts.values()),
    }


def validate(row, observed):
    group, engine, suite = row["group"], row["engine"], row["suite"]
    fields = {
        "group",
        "engine",
        "suite",
        "sha256",
        "eligible",
        "state",
        "tests",
        "exceptions",
        "ineligibleHits",
    }
    require(row.keys() - {"replayOf"} == fields, "Unknown Web field")
    require(
        group in evidence.GROUPS
        and suite in evidence.SUITES
        and (group == "B" or suite not in evidence.B_ONLY)
        and engine in (("node",) if suite in web.NODE_SUITES else evidence.ENGINES)
        and type(row["eligible"]) is bool
        and (not row["eligible"] or row["state"] == "complete")
        and re.fullmatch("[a-f0-9]{64}", row["sha256"]),
        "Invalid Web run",
    )
    totals = tap(row)
    for scope, ids in row["ineligibleHits"].items():
        require(
            row["state"] != "complete" and scope in {engine, "node"} and ids and ids == sorted(set(ids)),
            "Invalid ineligible scope",
        )
        for wid in ids:
            require(re.fullmatch(r"W[0-9]{2}-[0-9]{3}", wid) and wid in observed, "Invalid interaction")
            labels = observed[wid][group]["web"]
            require(
                any(evidence.CORES[scope] in labels.get(k, "") for k in ("直接", "间接", "ineligibleOnly")),
                "Unrelated Web hit",
            )
    return totals


def project(report, links, observed):
    """Reduce one original web.reconcile pair and compare every projected W with the live index."""
    group = report["source"]["group"]
    mapped = evidence.observed(observed)
    evidence.browser(mapped, group, links)
    for item in evidence.compact(mapped):
        require(item[group]["web"] == observed[item["id"]][group]["web"], "Different Web observation")
    runs = report["runs"]
    replays = [(r["replayOf"], name) for name, r in runs.items() if "replayOf" in r]
    if replays:
        copies = {name: dict(r) for name, r in runs.items()}
        for _, child in replays:
            del copies[child]["replayOf"]
        web.link_replays(copies, replays)
    # publish() adds the four digests after reconcile(). Accept the in-memory result too.
    hashes = {k: sha(b"".join(map(encoded, items))) for k, items in links.items()}
    require(report.get("sha256", hashes) == hashes, "Different runtime records")
    compact = web.compact(dict(report, sha256=hashes))["runs"]
    require(len(compact) == len(runs), "Duplicate run manifest")
    hits = defaultdict(lambda: defaultdict(set))
    for scope, items in links.items():
        for item in items:
            for sites in item.get("ineligibleHits", {}).values():
                for name, site in sites:
                    run = runs[name]
                    require(
                        not run["eligible"]
                        and scope in run["observedLines"]
                        and web.scope(run, site) == scope,
                        "Wrong runtime or eligible run",
                    )
                    hits[run["sha256"]][scope].add(item["id"])
    records = []
    for key, run in compact.items():
        totals = run.get("totals")
        engine = "node" if run["suite"] in web.NODE_SUITES else run["engine"]
        row = dict(
            group=group,
            sha256=key,
            suite=run["suite"],
            engine=engine,
            state=run["state"],
            eligible=run["eligible"],
            tests=totals["tests"] if totals else 0,
            exceptions=run.get("exceptions", []),
            ineligibleHits={k: sorted(v) for k, v in sorted(hits[key].items())},
        )
        if "replayOf" in run:
            row["replayOf"] = run["replayOf"]
        counts = validate(row, observed)
        require(
            (totals is None or totals == counts) and bool(run["exitCode"]) == (row["state"] == "failed"),
            "Different Web totals",
        )
        records.append(row)
    return records


def encode(summary_bytes, observed, records):
    """Rebuild the manifest digests and state totals against one A/B summary."""
    source = decode(summary_bytes)
    require(
        re.fullmatch("[a-f0-9]{40}", source["checkout"])
        and source["indexSha256"] == sha(b"".join(map(encoded, observed.values()))),
        "Wrong Web index",
    )
    runs = {g: {} for g in evidence.GROUPS}
    totals = {g: Counter() for g in evidence.GROUPS}
    hits = set()
    for row in records:
        counts = validate(row, observed)
        group, key = row["group"], row["sha256"]
        require(all(key not in batch for batch in runs.values()), "Repeated Web run")
        runs[group][key] = row
        totals[group].update(
            tapFailed=counts["fail"],
            tapSkipped=counts["skipped"],
            nonTapFailed=int(not counts["tests"] and row["state"] == "failed"),
        )
        for scope, ids in row["ineligibleHits"].items():
            hits.update((group, evidence.CORES[scope], wid) for wid in ids)
    for group, batch in runs.items():
        expected = source["groups"][group]
        require(sha(encoded(sorted(batch))) == expected["manifestDigest"], "Different browser manifests")
        require(Counter(r["state"] for r in batch.values()) == expected["runStates"], "Different run states")
        covered = {(r["suite"], evidence.CORES[r["engine"]]) for r in batch.values()}
        required = {(suite, code) for suite, codes in expected["suiteSelections"].items() for code in codes}
        required.update(
            (suite, evidence.CORES[engine])
            for suite in evidence.BROWSER
            for engine in expected["historyFiles"]
        )
        require(required <= covered, "Missing Web suite or engine")
        eligible = {evidence.CORES[r["engine"]] for r in batch.values() if r["eligible"]}
        if eligible:
            eligible.add("N")  # A mixed browser suite can execute Node-only assertions.
        for key, row in batch.items():
            seen = {key}
            while "replayOf" in row:
                parent = row["replayOf"]
                require(
                    parent in batch
                    and parent not in seen
                    and batch[parent]["state"] != "complete"
                    and all(batch[parent][k] == row[k] for k in ("suite", "engine", "tests")),
                    "Invalid replay",
                )
                seen.add(parent)
                row = batch[parent]
        for wid, record in observed.items():
            levels = record[group]["web"]
            require(set(levels.get("直接", "") + levels.get("间接", "")) <= eligible, "No eligible Web batch")
            for code in levels.get("ineligibleOnly", ""):
                require((group, code, wid) in hits, "Missing ineligible hit")
    body = b"".join(encoded(batch[k]) for batch in runs.values() for k in sorted(batch))
    header = dict(
        schema="fe13-web-records-1",
        checkout=source["checkout"],
        summarySha256=sha(summary_bytes),
        indexSha256=source["indexSha256"],
        runsSha256=sha(body),
        counts=totals,
    )
    return encoded(header) + body


def load(data, summary_bytes, observed):
    header, *records = map(decode, data.splitlines())
    require(encode(summary_bytes, observed, records) == data, "Different Web records")
    return header, records


def collect(folders, summary_bytes, observed):
    summary = decode(summary_bytes)
    records = []
    for group in evidence.GROUPS:
        report, links = audit(folders[group])
        expected = summary["groups"][group]
        require(
            report["source"] == expected["source"]
            and report["summary"] == expected["browser"]
            and report["retired"] == summary["retired"],
            "Wrong Web audit group",
        )
        require(
            evidence.group_selection(group, report["runs"]) == expected["suiteSelections"], "Different suites"
        )
        nodes = {r["node"] for r in report["runs"].values() if "diagnostic" not in r}
        require(nodes == {summary["runtimeVersions"]["webNode"]}, "Different Node version")
        records.extend(project(report, links, observed))
    return encode(summary_bytes, observed, records)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--commit", required=True)
    p.add_argument("--evidence-dir", required=True, type=Path)
    p.add_argument("--a", type=Path)
    p.add_argument("--b", type=Path)
    operation = p.add_mutually_exclusive_group(required=True)
    operation.add_argument("--out", type=Path)
    operation.add_argument("--check", type=Path)
    args = p.parse_args(argv)
    try:
        require(bool(args.a) == bool(args.b) and (args.check or args.a), "Supply both Web audits")
        rows = index(read_reports(ROOT / "docs/progress/frontend-fe13-features.jsonl"))
        path = args.evidence_dir / "summary.json"
        summary = path.read_bytes()
        _, _, observed = observations.load(args.evidence_dir, args.commit, rows)
        require(path.read_bytes() == summary, "Changed summary")
        folders = dict(A=args.a, B=args.b)
        if args.check:
            data = args.check.read_bytes()
            load(data, summary, observed)
            if args.a:
                require(collect(folders, summary, observed) == data, "Different Web histories")
        else:
            require(
                args.out.resolve().is_relative_to(ROOT / ".local")
                and not args.out.exists()
                and not args.out.is_symlink(),
                "Expected new private file",
            )
            data = collect(folders, summary, observed)
            with args.out.open("xb") as out:
                out.write(data)
        print("Web batch index only", sha(data))
        return 0
    except ERRORS:
        print("Web batch index rejected", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
