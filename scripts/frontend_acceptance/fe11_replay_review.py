"""Compare FE11 replay results against the original per-engine oracle.

Pass means that a complete, isolated run reproduced the selected assertion set.
It includes tests of deliberate refusals. It never sets a product W to 'passed'.
Run with --partial only while the isolated replay is still writing results.jsonl.
"""

import argparse
from collections import Counter, defaultdict
from functools import cache
import json
from pathlib import Path
import re

from matrix import BOOK, require
from pair_evidence import (
    ENGINES,
    PAIRED_STAGES,
    assertion_key,
    identities,
    matches,
    read_reports,
    resources,
    summarize,
    w_ids,
)
from review_pairs import verify_assertion
from run_pairs import select


GROUPS = {"A": "python", "B": "python", "C": "rust", "D": "rust"}
NEGATIVE = re.compile(r"(?:blocked|unavailable|unsupported|refused|gap)", re.IGNORECASE)


def references():
    """Use fe11_replay.jobs ordering. Retain the earlier sources when an input repeats."""
    history = defaultdict(list)
    active = {
        item["id"]
        for file in (BOOK / "interactions").glob("*.jsonl")
        for item in read_reports(file)
        if item.get("life", "生效") == "生效"
    }
    for files in PAIRED_STAGES.values():
        for file in reversed(files):
            archive = read_reports(file)
            source = {r["id"]: f"{file.name}:{i}" for i, r in enumerate(archive, 1) if r["record"] == "pair"}
            for case, engine, reports in select(archive):
                require(w_ids(case, engine, reports) <= active, "Inactive W in replay oracle")
                history[case, engine].append((source[case.name], reports))
    return history


def oracles(history):
    """Group equivalent oracles, ignoring line moves only as specified by pair_evidence.matches."""
    groups = []
    for origin, reports in reversed(history):
        for sources, other in groups:
            if matches(reports, other):
                sources.append(origin)
                break
        else:
            groups.append(([origin], reports))
    return groups


def oracle_differences(groups):
    """Keep changed assertions in the same order as references, latest first."""
    sets = [
        Counter(
            assertion_key(check)
            for report in reports
            for column in ("checks", "serviceChecks")
            for check in report.get(column, ())
        )
        for _, reports in groups
    ]
    shared = sets[0]
    for values in sets[1:]:
        shared = shared & values
    return [[json.loads(key) for key in (values - shared).elements()] for values in sets]


def load_results(folder, names, partial):
    data = (folder / "results.jsonl").read_bytes()
    if partial and not data.endswith(b"\n"):
        data = data[: data.rfind(b"\n") + 1]
    statuses = {}
    for line in data.splitlines():
        row = json.loads(line)
        name, status = row["name"], row["status"]
        require(name in names and name not in statuses, "Unknown or duplicate result")
        require(isinstance(status, str) and re.fullmatch("[a-zA-Z]+", status), "Bad result status")
        statuses[name] = status
    require(partial or statuses.keys() == names, "Incomplete results, use --partial for in-progress runs")
    return statuses


@cache
def source_lines(file):
    return file.read_text().splitlines()


def observations(root, reports):
    """Check actual, not archived, line numbers in the private test source snapshot."""
    for row, report in enumerate(reports, 1):
        for column in ("checks", "serviceChecks"):
            for number, check in enumerate(report.get(column, ()), 1):
                path, _ = check["check"].rsplit(":", 1)
                verify_assertion(check, {path: source_lines(root / path)})
                yield dict(row=row, column=column, index=number, **check)


def diagnose(raw, groups, case, engine, assets):
    """Provide safe failure categories only. A partial transcript is never evidence of a pass."""
    if not raw:
        return {"failure": "no-report"}
    last = raw[-1]
    if not isinstance(last, dict):
        return {"failure": "invalid-report"}
    if "failed" in last or "rejected" in last or "boundary" in last:
        kind = last.get("kind")
        return {"failure": kind if kind in ("assertion", "timeout", "exception") else "fixture"}
    try:
        current = summarize(case, engine, raw, assets, raw[0]["browserVersion"])
        matched = [n for n, (_, old) in enumerate(groups) if matches(current, old)]
    except (KeyError, ValueError, IndexError, TypeError, AttributeError):
        return {"failure": "invalid-report"}
    if matched:
        return {"failure": "runner" if 0 in matched else "earlier-oracle", "matches": matched}
    return {"failure": "different-oracle"}


def inspect_run(name, case, engine, groups, run, sources):
    root, folder, assets, statuses = run
    if name not in statuses:
        return {"status": "pending"}
    status = statuses[name]
    file = folder / (name + ".jsonl")
    if status != "pass":
        try:
            detail = diagnose(read_reports(file), groups, case, engine, assets)
        except (ValueError, OSError):
            detail = {"failure": "unreadable-report"}
        return {"status": "failed", "runner": status, **detail}
    raw = read_reports(file)
    require(raw, f"Missing successful reports: {name}")
    version = raw[0]["browserVersion"]
    current = summarize(case, engine, raw, assets, version)
    require(matches(current, groups[0][1]), f"Changed assertion set: {name}")
    actual = w_ids(case, engine, current)
    require(actual == w_ids(case, engine, groups[0][1]), f"Changed W references: {name}")
    checks = list(observations(root, current))
    direct = [c for c in checks if c["column"] == "checks"]
    denied = identities(c for c in direct if NEGATIVE.search(c["id"]))
    result = dict(status="pass", browserVersion=version, checks=len(direct), w=sorted(actual))
    if derived := actual - identities(direct):
        result["derived"] = sorted(derived)
    if denied:
        result["negativeSuffix"] = sorted(denied)
    if sources:
        result["observations"] = checks
    return result


def compare(history, folders, partial=False, sources=False):
    runs = {}
    for group, folder in folders.items():
        root = folder.parent.parent
        names = {c.name + "-" + e for c, e in history if c.backend == GROUPS[group]}
        require(len(names) == sum(c.backend == GROUPS[group] for c, _ in history), "Duplicate scenario name")
        runs[group] = (
            root,
            folder,
            resources(root / "frontend/dist"),
            load_results(folder, names, partial),
        )
    rows = []
    versions = {}
    for left, right in ("AC", "BD"):
        if left in runs and right in runs:
            require(runs[left][2] == runs[right][2], f"Mixed frontend builds in {left}/{right}")
    for (case, engine), entries in history.items():
        labels = [k for k in folders if GROUPS[k] == case.backend]
        if not labels:
            continue
        groups = oracles(entries)
        expected = w_ids(case, engine, groups[0][1])
        name = case.name + "-" + engine
        row = dict(
            name=name,
            scenario=case.name,
            engine=engine,
            backend=case.backend,
            expectedW=sorted(expected),
            references=[refs for refs, _ in groups],
        )
        if len(groups) > 1:
            row["oracleDifferences"] = oracle_differences(groups)
        for k in labels:
            record = row[k] = inspect_run(name, case, engine, groups, runs[k], sources)
            if record["status"] == "pass":
                version = record["browserVersion"]
                require(versions.setdefault(engine, version) == version, f"Mixed {engine} versions")
        rows.append(row)
    return rows, {k: run[2] for k, run in runs.items()}


def counts(rows, group):
    seen, expected, incomplete, flagged, derived = (set() for _ in range(5))
    covered = defaultdict(set)
    explicit = set()
    versions = {}
    statuses, failures = Counter(), Counter()
    for row in rows:
        if group not in row:
            continue
        result = row[group]
        statuses[result["status"]] += 1
        expected.update(row["expectedW"])
        if result["status"] != "pass":
            incomplete.update(row["expectedW"])
            if "failure" in result:
                failures[result["failure"]] += 1
            continue
        versions[row["engine"]] = result["browserVersion"]
        seen.update(result["w"])
        explicit.update(set(result["w"]) - set(result.get("derived", ())))
        flagged.update(result.get("negativeSuffix", []))
        derived.update(result.get("derived", []))
        for key in result["w"]:
            covered[row["scenario"], key].add(row["engine"])
    three = {key for (_, key), engines in covered.items() if engines == set(ENGINES)}
    return dict(
        jobs=statuses,
        versions=versions,
        explicitW=len(explicit),
        failures=failures,
        expectedW=len(expected),
        observedW=len(seen),
        negativeSuffixW=len(flagged),
        derivedW=len(derived),
        sameInputThreeEnginesW=len(three),
        everyExpectedRunW=len(seen - incomplete),
    )


def summary(rows, assets):
    result = {k: dict(assets=v, **counts(rows, k)) for k, v in assets.items()}
    result["multipleOracles"] = sum(len(r["references"]) > 1 for r in rows)
    for first, second in ("AB", "CD"):
        if first in assets and second in assets:
            result[first + second] = Counter(
                r[first]["status"] + "/" + r[second]["status"] for r in rows if first in r
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in GROUPS:
        parser.add_argument(
            "--" + label.lower(), dest=label, type=Path, help="Private .local/fe11-* directory"
        )
    parser.add_argument("--partial", action="store_true", help="Mark missing results pending")
    parser.add_argument("--jsonl", action="store_true", help="Per input and engine, including failed jobs")
    parser.add_argument("--sources", action="store_true", help="Include actual checks and positions in JSONL")
    args = parser.parse_args()
    folders = {k: getattr(args, k).resolve(strict=True) for k in GROUPS if getattr(args, k)}
    if not folders or len(folders) != len(set(folders.values())) or (args.sources and not args.jsonl):
        parser.error("Use distinct run directories and request --sources only with --jsonl")
    rows, assets = compare(references(), folders, args.partial, args.sources)
    for item in rows if args.jsonl else [summary(rows, assets)]:
        print(json.dumps(item, ensure_ascii=False))


if __name__ == "__main__":
    main()
