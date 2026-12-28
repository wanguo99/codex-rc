"""Audit archived phase evidence against product IDs and the append-only progress file."""

import argparse
from collections import Counter
import json
import re
import subprocess

from matrix import PROGRESS, INVENTORY, ROOT, matrix, validate, require, index


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def git_tree(commit):
    require(bool(re.fullmatch("[0-9a-f]{40}", commit)), "Expected a full commit ID")
    return set(
        subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", commit], cwd=ROOT, text=True
        ).splitlines()
    )


def check_archive(phase, path, definitions, progress):
    records = read_rows(path)
    build = records[0]
    require(build["record"] == "snapshot" and build["inventoryCommit"] == INVENTORY, "Wrong inventory")
    source = git_tree(build["commit"])
    tests = git_tree(build["verificationCommit"])
    suites = index(row for row in records if row["record"] == "suite")
    pairs = index(row for row in records if row["record"] == "pair")
    service = index(row for row in records if row["record"] == "case")
    cases = index(row for row in records if row["record"] == "interaction")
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
        require(t["owner"] == d["owner"] and t["features"] == d["features"], f"Wrong owner or feature {k}")
        require(t["direct"] == d["transport"] and t["required"] == d["requires"], f"Wrong contract {k}")
        require(t["input"] == d["case"]["trigger"] and t["definition"] == d["definition"], f"Wrong entry {k}")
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
        require(len(updates) == 1, f"Expected one progress entry at {anchor}")
        u = updates[0]
        require(u["commit"] == build["commit"] and u["inventoryCommit"] == INVENTORY, f"Stale revision {k}")
        require(
            all(u[field] == t[field] for field in ("locations", "status", "remaining", "difference")),
            f"Stale verdict {k}",
        )
        require(
            u["evidence"]["features"] == d["features"] and u["evidence"]["owner"] == d["owner"],
            f"Stale ownership {k}",
        )
    return Counter(cases[k]["status"] for k in owned)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", nargs="+", choices=[f"FE{n}" for n in range(2, 10)])
    args = parser.parse_args()
    rows = matrix()
    validate(rows)
    definitions = index(rows)
    progress = index(read_rows(PROGRESS))
    for phase in args.phase:
        path = PROGRESS.parent / f"frontend-{phase.lower()}.jsonl"
        counts = check_archive(phase, path, definitions, progress)
        print(phase, sum(counts.values()), dict(counts))


if __name__ == "__main__":
    main()
