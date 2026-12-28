"""Audit archived phase evidence against product IDs and the append-only progress file."""

import argparse
from collections import Counter
from functools import cache
import json
import re
import subprocess

from fe11_snapshot import progress_views
from matrix import PROGRESS, INVENTORY, ROOT, matrix, validate, require, index

PHASES = tuple(f"FE{n}" for n in range(1, 10))


def read_rows(path):
    if path == PROGRESS:
        return progress_views(path)[0]
    return [json.loads(line) for line in path.read_text().splitlines()]


@cache
def git_tree(commit):
    require(bool(re.fullmatch("[0-9a-f]{40}", commit)), "Expected a full commit ID")
    return set(
        subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", commit], cwd=ROOT, text=True
        ).splitlines()
    )


def first_phase_pairs(path, build, pairs):
    """FE1 kept a second build in the same Rust file. Only the first four records apply here."""
    snapshot, *rows = read_rows(path)[:4]
    require(
        snapshot["record"] == "snapshot"
        and snapshot["commit"] == build["commit"]
        and snapshot["inventoryCommit"] == INVENTORY,
        "Wrong FE1 Rust snapshot",
    )
    tests = git_tree(snapshot["testCommit"])
    require(index(rows).keys() == pairs.keys(), "Missing FE1 Rust groups")
    result = {}
    for n, row in enumerate(rows, 2):
        name = row["id"]
        require(
            row["record"] == "pair" and row["backend"] == "rust" and row["commit"] == build["commit"],
            f"Wrong FE1 Rust pairing {name}",
        )
        python = pairs[name]
        require(
            set(row["engines"]) == set(python["engines"]) == {"chromium", "firefox", "webkit"}
            and python["manifestSha256"] == snapshot["manifestSha256"]
            and python["publicFiles"] == snapshot["publicFiles"],
            f"Mismatched FE1 pairing {name}",
        )
        for check in [*row["checks"], *row["serviceChecks"]]:
            require(check["check"].rsplit(":", 1)[0] in tests, "Unknown FE1 Rust test")
        result[name] = (f"{path.name}:{n}", row)
    return snapshot, result


def first_phase_entry(t, updates, build, source, rust):
    """Resolve FE1 named checks and separately appended Rust results without rewriting the archive."""
    k = t["id"]
    require(len(updates) == 1 + bool(t.get("pair")), f"Wrong number of FE1 results {k}")
    u = updates[0]
    require(u["evidence"]["stage"] == "FE1.7" and t["focus"] and t["fixtures"], f"Missing FE1 result {k}")
    require(u["locations"] and set(u["locations"]) <= source, f"Missing FE1 implementation {k}")
    if len(updates) == 1:
        return u
    snapshot, groups = rust
    extra = updates[1]
    ev = extra["evidence"]
    require(
        ev["stage"] == "FE1.7-Rust"
        and extra["commit"] == build["commit"]
        and extra["inventoryCommit"] == INVENTORY
        and extra["locations"] == u["locations"]
        and ev["testCommit"] == snapshot["testCommit"]
        and ev["rustBase"] == snapshot["rustBase"]
        and ev["owner"] == t["owner"]
        and ev["features"] == u["evidence"]["features"],
        f"Stale FE1 Rust result {k}",
    )
    refs = set()
    expected = set()
    for ref in t["pair"]:
        name, key = ref.rsplit("#", 1)
        line, row = groups[name]
        refs.add(line)
        checks = {v["id"] for v in row["checks"]}
        if key in row["pythonOnly"]:
            # Missing legacy redirects and the unnegotiated transcript
            # extension have boundary checks, never a business success.
            require(key not in checks and extra["status"] != "已验证通过", f"False FE1 success {k}")
            if k in {"W01-003", "W01-004"}:
                require("FE1-Rust-alias" in checks, f"Missing alias check {k}")
                expected.add("FE1-Rust-alias")
            else:
                require(k in {"W22-051", "W22-056"} and "FE1-snapshot" in checks, f"Missing fallback {k}")
                expected.add("未协商扩展，验证基础快照和增量")
        else:
            require(key in checks, f"Missing FE1 Rust check {k}")
            expected.add(key)
    require(
        set(ev["references"]) == {*u["evidence"]["references"], "frontend-fe1-rust.jsonl:1", *refs}
        and set(ev["rustChecks"]) == expected,
        f"Wrong FE1 Rust reference {k}",
    )
    return extra


def check_archive(phase, path, definitions, progress, results=None):
    records = read_rows(path)
    build = records[0]
    require(build["record"] == "snapshot" and build["inventoryCommit"] == INVENTORY, "Wrong inventory")
    source = git_tree(build["commit"])
    first = phase == "FE1"
    tests = git_tree(build["commit"] if first else build["verificationCommit"])
    suites = index(row for row in records if row["record"] == "suite")
    pairs = index(row for row in records if row["record"] == "pair")
    service = index(row for row in records if row["record"] == "case")
    cases = index(row for row in records if row["record"] == "interaction")
    rust = first_phase_pairs(path.with_name("frontend-fe1-rust.jsonl"), build, pairs) if first else None
    statuses = Counter()
    owned = {k for k, v in definitions.items() if v["owner"].split(".")[0] == phase}
    expected = owned | (
        {k for k, v in definitions.items() if "delta" in v["priority"]} if phase == "FE2" else set()
    )
    require(owned and cases.keys() == expected and len(cases) == build["total"], "Phase coverage mismatch")
    require(sum(bool(t["checks"]) for t in cases.values()) == build["hits"], "Hit count mismatch")
    for pair in pairs.values():
        require(pair["engines"] and pair["checks"], "Empty pairing")
        for check in pair["checks"]:
            if check.get("check"):
                require(check["check"].rsplit(":", 1)[0] in tests, "Unknown pairing file")
    for number, t in enumerate(records, 1):
        if t["record"] != "interaction":
            continue
        k = t["id"]
        d = definitions[k]
        require(t["owner"] == d["owner"], f"Wrong owner {k}")
        if not first:
            require(t["features"] == d["features"], f"Wrong feature {k}")
            require(t["direct"] == d["transport"] and t["required"] == d["requires"], f"Wrong contract {k}")
            require(
                t["input"] == d["case"]["trigger"] and t["definition"] == d["definition"], f"Wrong entry {k}"
            )
            require(t["locations"] and set(t["locations"]) <= source, f"Missing implementation {k}")
        require(not t["missing"] and not t["missingDelta"], f"Missing observations {k}")
        require(t["checks"] or t.get("python") or t.get("relatedPython"), f"No outcome {k}")
        expected_refs = {ref for ref, (kind, _) in d["baseline"]["references"].items() if kind == "断言"}
        actual_refs = {ref.removeprefix("replacement:") for ref in t["checks"]}
        require(expected_refs <= actual_refs, f"Missing original or replacement assertions {k}")
        groups_to_check = list(t["checks"].values())
        if "additional" in t:
            groups_to_check.append(t["additional"])
        if d["baseline"]["scope"] == "浏览器条件":
            require("result" in t["checks"], f"Missing result after wait {k}")
        if "delta" in d["priority"]:
            require(t.get("python") or "delta" in t["checks"], f"Missing delta {k}")
        for groups in groups_to_check:
            require(groups, f"Empty result {k}")
            for run, files in groups.items():
                require(run in suites and files and files.keys() <= tests, f"Unknown run or test {k}")
                for lines in files.values():
                    require(lines and all(type(n) is int and n > 0 for n in lines), f"Bad lines {k}")
        for ref in [*t.get("python", []), *t.get("review", [])]:
            require(ref.split(":", 1)[0] in tests, f"Unknown extra test {k}")
        for ref in t.get("pair", []):
            name, n = ref.rsplit("#", 1)
            if first:
                require(
                    name in pairs and n.split(".")[0] == k and n in {c["id"] for c in pairs[name]["checks"]},
                    f"Wrong named pair {k}",
                )
                continue
            require(name in pairs and n.isdecimal(), f"Bad pair reference {k}")
            choices = pairs[name]["checks"]
            require(
                1 <= int(n) <= len(choices) and choices[int(n) - 1]["id"].split(".")[0] == k,
                f"Wrong pair {k}",
            )
        for ref, scenario in t.get("relatedPair", {}).items():
            name, n = ref.rsplit("#", 1)
            require(name in pairs and n.isdecimal(), f"Bad scenario reference {k}")
            checks = pairs[name]["checks"]
            require(
                1 <= int(n) <= len(checks) and checks[int(n) - 1]["id"] == scenario,
                f"Wrong related scenario {k}",
            )
        for ref in t.get("relatedPython", []):
            require(service[ref]["passed"] and k in service[ref]["items"], f"Wrong service test {k}")
        anchor = f"{path.name}:{number}"
        updates = [u for u in progress[k]["updates"] if anchor in u["evidence"].get("references", [])]
        if first:
            u = first_phase_entry(t, updates, build, source, rust)
        else:
            require(len(updates) == 1, f"Expected one progress entry at {anchor}")
            u = updates[0]
            require(
                all(u[field] == t[field] for field in ("locations", "status", "remaining", "difference")),
                f"Stale verdict {k}",
            )
        require(u["commit"] == build["commit"] and u["inventoryCommit"] == INVENTORY, f"Stale revision {k}")
        require(
            u["evidence"]["features"] == d["features"] and u["evidence"]["owner"] == d["owner"],
            f"Stale ownership {k}",
        )
        if k in owned:
            statuses[u["status"]] += 1
            if results is not None:
                require(k not in results, f"Duplicate owner {k}")
                results[k] = (anchor, t, u)
    return statuses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", nargs="*", metavar="FE1..FE9")
    parser.add_argument("--all", action="store_true", help="audit every phase once in order")
    args = parser.parse_args()
    if bool(args.phase) == args.all or not set(args.phase) <= set(PHASES):
        parser.error("Choose one or more FE1..FE9 phases or --all")
    if len(set(args.phase)) != len(args.phase):
        parser.error("Duplicate phase")
    rows = matrix()
    validate(rows)
    definitions = index(rows)
    progress = index(read_rows(PROGRESS))
    for phase in PHASES if args.all else args.phase:
        path = PROGRESS.parent / f"frontend-{phase.lower()}.jsonl"
        counts = check_archive(phase, path, definitions, progress)
        print(phase, sum(counts.values()), dict(counts))


if __name__ == "__main__":
    main()
