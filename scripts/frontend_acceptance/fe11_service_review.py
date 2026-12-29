"""Audit complete FE11 service runs and emit only source-linked observations.

Inputs are private folders printed by fe11_services.py, directly under .local
in each isolated test copy. An observed result may identify a capability gap.
With --partial, unfinished entries cannot contribute evidence.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from fe11_replay_review import NEGATIVE, observations
from fe11_services import probes
from matrix import require
from pair_evidence import ENGINES, identities, read_reports, resources, summarize

GROUP = {"A", "B", "C", "D"}


def inputs(group, supplement=False, retention=False, drained=False):
    require(group in GROUP, "Unknown service group")
    return {(p.name, e): p for p in probes(group, supplement, retention, drained) for e in ENGINES}


def complete_lines(path, partial):
    data = path.read_bytes()
    if partial and not data.endswith(b"\n"):
        data = data[: data.rfind(b"\n") + 1]
    require(not data or data.endswith(b"\n"), "Truncated service results")
    return [json.loads(line) for line in data.splitlines()]


def classify_failure(raw):
    if not raw:
        return {"failure": "no-report"}
    last = raw[-1]
    if not isinstance(last, dict):
        return {"failure": "invalid-report"}
    category = last.get("kind")
    result = {"failure": category if category in ("assertion", "timeout", "exception") else "fixture"}
    # The recorder stores the last stage reached, not necessarily the cause.
    # Do not publish raw stderr, exceptions or parameters.
    stage = last.get("failed")
    if isinstance(stage, str) and re.fullmatch(r"[a-zA-Z0-9._-]{1,90}", stage):
        result["stage"] = stage
    return result


def successful(root, probe, engine, row, raw, assets):
    require(re.fullmatch(r"[0-9]+(?:[.][0-9]+){0,4}", row["version"]), "Invalid engine version")
    reports = summarize(probe, engine, raw, assets, row["version"])
    checks = list(observations(root, reports))
    require(checks and checks == row["checks"], "Changed checks")
    require(row["limits"] == reports[0]["limits"], "Changed limits")
    selected = defaultdict(list)
    for c in checks:
        require(re.fullmatch(r"[A-Za-z0-9._-]+", c["id"]), "Unexpected check label")
        selected[c["column"]].append([c["id"], c["check"]])
    negative = [c for c in checks if NEGATIVE.search(c["id"])]
    direct = [c for c in checks if c["column"] == "checks" and c not in negative]
    return dict(
        status="observed",
        version=row["version"],
        gaps=sorted({c["id"] for c in negative if c["id"].lower().endswith(".gap")}),
        negative=sorted({c["id"] for c in negative}),
        directW=sorted(identities(direct)),
        **selected,
    )


def review(group, folder, binary=None, partial=False, supplement=False, retention=False, drained=False):
    expected = inputs(group, supplement, retention, drained)
    require(folder.parent.name == ".local", "Provide the original private service directory")
    root = folder.parent.parent
    assets = resources(root / "frontend/dist")
    snapshot = json.loads((folder / "snapshot.json").read_text())
    required = dict(group=group, selected=len(expected), **assets)
    if supplement:
        required["supplement"] = True
    if drained:
        required["drained"] = True
    if retention:
        required["retention"] = True
    require((binary is not None) == (group in "CD"), "Specify the exact tested Rust binary")
    if binary:
        required["rustSha256"] = sha256(binary.read_bytes()).hexdigest()
    require(snapshot == required, "Different build, subset of inputs, or wrong service")
    results = {}
    for row in complete_lines(folder / "results.jsonl", partial):
        key = row["name"], row["engine"]
        require(key in expected and key not in results, "Unknown or duplicate service result")
        probe = expected[key]
        require(row["args"] == list(probe.args), "Input arguments differ")
        require(row["status"] in ("observed", "failed"), "Unknown completion status")
        stem = "-".join(key)
        file = folder / (stem + ".jsonl")
        if row["status"] == "failed":
            require(
                not (row.get("checks") or row.get("serviceChecks") or row.get("directW")),
                "Failed service run cannot claim checks",
            )
            try:
                raw = read_reports(file)
            except (OSError, ValueError):
                raw = []
            results[key] = dict(status="failed", **classify_failure(raw))
            continue
        require("reason" not in row, "Failed worker")
        log = (folder / (stem + ".log")).read_text(errors="replace")
        require(not re.search("Traceback|handler failed|AssertionError|unhandled", log), "Fixture error")
        results[key] = successful(root, probe, key[1], row, read_reports(file), assets)
    require(partial or results.keys() == expected.keys(), "Incomplete service run")
    return snapshot, {key: results.get(key, {"status": "pending"}) for key in expected}


def combine(runs):
    sets = {
        (s.get("supplement", False), s.get("retention", False), s.get("drained", False))
        for s, _ in runs.values()
    }
    require(len(sets) == 1, "Different service sets")
    versions = {}
    rows = defaultdict(dict)
    data = {}
    for group, (snapshot, results) in runs.items():
        peer = "main" if group in "AC" else "candidate"
        assets = {k: v for k, v in snapshot.items() if k not in ("group", "selected", "rustSha256")}
        require(data.setdefault(peer, assets) == assets, f"Different frontends for {peer}")
        for (name, engine), result in results.items():
            if result["status"] == "observed":
                version = result["version"]
                require(versions.setdefault(engine, version) == version, "Different engine versions")
            rows[name, engine][group] = result
    return [dict(name=name, engine=engine, **entry) for (name, engine), entry in sorted(rows.items())]


def summary(runs, rows):
    counts = {}
    for group, (snapshot, entries) in runs.items():
        seen = set()
        statuses, failures = Counter(), Counter()
        negative = Counter()
        checks = 0
        for item in entries.values():
            statuses[item["status"]] += 1
            if item["status"] == "failed":
                failures[item["failure"]] += 1
            seen.update(item.get("directW", []))
            negative.update(item.get("negative", []))
            checks += len(item.get("checks", [])) + len(item.get("serviceChecks", []))
        counts[group] = dict(
            snapshot,
            statuses=statuses,
            gapRuns=sum(bool(entry.get("gaps")) for entry in entries.values()),
            failures=failures,
            negative=negative,
            checks=checks,
            directW=len(seen),
        )
    for first, last in ("AB", "CD"):
        if first in counts and last in counts:
            counts[first + last] = Counter(
                "/".join(row.get(k, {}).get("status", "-") for k in (first, last))
                for row in rows
                if first in row or last in row
            )
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for group in sorted(GROUP):
        parser.add_argument("--" + group.lower(), type=Path)
        if group in "CD":
            parser.add_argument("--" + group.lower() + "-binary", type=Path)
    sets = parser.add_mutually_exclusive_group()
    sets.add_argument("--supplement", action="store_true")
    sets.add_argument("--retention", action="store_true")
    sets.add_argument("--drained", action="store_true")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--jsonl", action="store_true")
    args = parser.parse_args()
    runs = {
        name: review(
            name,
            folder.resolve(strict=True),
            getattr(args, name.lower() + "_binary", None),
            args.partial,
            args.supplement,
            args.retention,
            args.drained,
        )
        for name in sorted(GROUP)
        if (folder := getattr(args, name.lower()))
    }
    require(runs, "Provide at least one service folder")
    rows = combine(runs)
    if args.jsonl:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(summary(runs, rows), indent=2))


if __name__ == "__main__":
    main()
