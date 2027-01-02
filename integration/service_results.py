"""Validate each Rust service attempt. Keep retries separate and publish no fixture bodies."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

from batch import ROOT, read_pins
from evidence import checked_group, context
from prepare_matrix import git
from scripts.build.common import digest, require
from service_lab import ADAPTERS, BE, REFRESHED, REFRESH_MAIN, REVIEWED, suite_names

CATALOG = "96bfb9827022a14cb3f346e90b5b1b418ddf2cd9"
CONTRACT = "docs/product-inventory/contracts/web.jsonl"
SIDES = ("python", "rust", "mixed")
LINE = re.compile(r"(\d+)/(\d+) ([a-z0-9_]+) exit=(-?\d+) seconds=(\d+\.\d)")


def routes(pins):
    data = git(ROOT, "show", pins["main"] + ":" + CONTRACT)
    require(data == git(ROOT, "show", CATALOG + ":" + CONTRACT), "Review changed contracts")
    rows = [json.loads(line) for line in data.splitlines()]
    http = [r["id"] for r in rows if r["id"].startswith("H")]
    require(sorted(http) == [f"H{i:03d}" for i in range(1, 115)], "Changed HTTP IDs")
    return set(http)


def category(code):
    require(type(code) is int and 100 <= code <= 599, "Bad HTTP status")
    if 200 <= code < 300:
        return "checked"
    if code >= 500:
        return "error"
    return "rejected" if code >= 400 else "other"


def service_catalog(pins):
    if pins[BE] in REFRESHED:
        require(pins["main"] == REFRESH_MAIN, "Review changed Rust inventory")
        return REFRESH_MAIN
    require(pins[BE] == REVIEWED, "Review changed Rust harness")
    return CATALOG


def capture(path, name, sha, ids, catalog=CATALOG):
    data = json.loads(path.read_text())
    rows = data.pop("observations")
    require(
        data
        == dict(
            format="rust-contract-v1", script=f"test_rust_{name}.py", inventory=catalog, binarySha256=sha
        ),
        "Capture belongs to a different suite or binary",
    )
    unique = set()
    for op, side, kind, code in rows:
        require(
            op in ids and side in SIDES and kind in (category(code), "placeholder"), "Invalid observation"
        )
        unique.add((op, side, kind, code))
    require(sorted(unique) == [tuple(row) for row in rows], "Duplicate or disordered evidence")
    return rows


def attempt(folder, log, sha, ids, known, catalog=CATALOG):
    lines = log.read_text().splitlines()
    require(len(lines) > 1 and lines.pop(0) == f"Candidate {sha}", "Wrong candidate or empty log")
    failed = lines.pop() if lines[-1].startswith("Failed suites: ") else None
    results, facts, expected = {}, {}, set()
    for i, line in enumerate(lines, 1):
        match = LINE.fullmatch(line)
        require(match, "Incomplete run")
        index, size, name, code, duration = match.groups()
        require(int(index) == i and int(size) == len(lines), "Incomplete sequence")
        require(name in known and name not in results, "Unknown or repeated suite")
        transcript = folder / (name + ".log")
        expected.add(transcript.name)
        row = dict(exit=int(code), seconds=float(duration), log=digest(transcript))
        if not row["exit"]:
            raw = folder / (name + ".json")
            expected.add(raw.name)
            facts[name] = capture(raw, name, sha, ids, catalog)
            row.update(capture=digest(raw), samples=len(facts[name]))
        results[name] = row
    require(results and {p.name for p in folder.iterdir()} == expected, "Missing or stale captures")
    errors = sorted(k for k, v in results.items() if v["exit"])
    require(failed == ("Failed suites: " + " ".join(errors) if errors else None), "Failure list mismatch")
    return results, facts


def summarize(ids, known, attempts):
    history, observations = defaultdict(list), {}
    for mode, rows, facts in attempts:
        for name, row in rows.items():
            if mode == "initial":
                require(not history[name], "Repeated first run")
            else:
                require(history[name] and history[name][0]["exit"], "Retest without initial failure")
                require(
                    mode in ("repeat", "adapted") and (mode != "adapted" or name in ADAPTERS),
                    "Unreviewed adaptation",
                )
            history[name].append(dict(mode=mode, **row))
            if not row["exit"]:
                require(name not in observations, "Multiple successes require separate evidence")
                observations[name] = facts[name]
    require(history.keys() == set(known), "Missing service suite")
    http = {k: {} for k in sorted(ids)}
    for name, rows in sorted(observations.items()):
        for op, side, kind, code in rows:
            http[op].setdefault(side, {}).setdefault(kind, {}).setdefault(str(code), []).append(name)
    by_side = {}
    for side in SIDES:
        checked = {op for op, values in http.items() if "checked" in values.get(side, {})}
        by_side[side] = dict(checked=len(checked), missing=sorted(ids - checked))
    by_side["both"] = sorted(ids - set(by_side["python"]["missing"]) - set(by_side["rust"]["missing"]))
    return dict(
        attempted=len(history),
        initialFailures=sorted(name for name, rows in history.items() if rows[0]["exit"]),
        remainingFailures=sorted(name for name, rows in history.items() if rows[-1]["exit"]),
        adaptedPasses=sorted(
            name for name, rows in history.items() if rows[-1]["mode"] == "adapted" and not rows[-1]["exit"]
        ),
        noHttpSamples=sorted(name for name, rows in observations.items() if not rows),
        attempts=history,
        coverage=by_side,
        http=http,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pair", choices=("C", "D"), default="C")
    p.add_argument("--initial", nargs=2, action="append", type=Path, required=True, metavar=("FOLDER", "LOG"))
    p.add_argument("--repeat", nargs=2, action="append", type=Path, default=[], metavar=("FOLDER", "LOG"))
    p.add_argument("--adapted", nargs=2, action="append", type=Path, default=[], metavar=("FOLDER", "LOG"))
    a = p.parse_args()
    pins = read_pins(a.pins)
    ordered, ids = suite_names(pins), routes(pins)
    matrix = a.matrix.absolute()
    src = context(matrix, pins)
    _, proof = checked_group(matrix, src, a.pair)
    attempts = [
        (mode, *attempt(folder, log, proof["binarySha256"], ids, ordered, service_catalog(pins)))
        for mode in ("initial", "repeat", "adapted")
        for folder, log in getattr(a, mode)
    ]
    result = summarize(ids, ordered, attempts)
    result.update(
        group=a.pair,
        batch=src[0]["batch"],
        run=proof["run"],
        binarySha256=proof["binarySha256"],
        inventory=service_catalog(pins),
        excluded=["soak"],
    )
    with a.output.open("x") as stream:
        print(json.dumps(result, sort_keys=True, indent=2), file=stream)
    print(
        result["attempted"], result["initialFailures"], result["remainingFailures"], result["adaptedPasses"]
    )
    print({side: result["coverage"][side]["checked"] for side in SIDES}, len(result["coverage"]["both"]))


if __name__ == "__main__":
    main()
