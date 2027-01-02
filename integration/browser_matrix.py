"""Compare identical browser inputs without combining versions, retries or missing reports."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import read_pins
from coverage_index import table
from increment import validate
from paired import CASES, ENGINES
from rollup import identity
from scripts.build.common import digest, require
from verify_matrix import checked, expect

ORDER = "ABCD"
FAILURES = {
    "assertion": "断言",
    "timeout": "超时",
    "fixture-or-report": "夹具或报告",
    "gap-reproduced": "已复现差距",
}


def setup(root, pins):
    names = [root / k for k in ("matrix.json", "increment.json") if (root / k).exists()]
    require(len(names) == 1, "Choose a single matrix")
    matrix = checked(names[0])
    require({k: v["commit"] for k, v in matrix["branches"].items()} == pins, "Different fixed sources")
    groups = matrix["groups"]
    if names[0].name == "increment.json":
        expect(matrix, kind="incremental")
        validate(groups, {r["run"] for r in groups.values()})
    else:
        require(set(groups) == set(ORDER) and "kind" not in matrix, "Incomplete matrix")
    require(
        len({g["run"] for g in groups.values()}) == len(groups)
        and len({g["binarySha256"] for g in groups.values()}) == len(groups),
        "Reused service",
    )
    return matrix, {names[0].name: digest(names[0])}


def verdict(row, matrix):
    group, case, engine, view = identity(row)
    require(
        group in matrix["groups"] and case in CASES and engine in ENGINES and view in ("desktop", "touch"),
        "Unknown input",
    )
    expect(row, batch=matrix["batch"], run=matrix["groups"][group]["run"])
    require(
        type(row["assets"]) is bool
        and type(row["passed"]) is bool
        and type(row["exit"]) is int
        and isinstance(row["checks"], list),
        "Invalid result",
    )
    if row["passed"]:
        require(
            row["assets"]
            and row["exit"] == 0
            and row["checks"]
            and row.get("browser")
            and "reason" not in row
            and "failure" not in row,
            "Unverified success",
        )
        return "通过"
    require(
        row["reason"] in FAILURES and re.fullmatch("[A-Za-z0-9_.:-]+", row["failure"]),
        "Unreviewed failure",
    )
    if row["reason"] == "gap-reproduced":
        require(row["exit"] == 0 and row["assets"] and row["failure"].endswith(".gap"), "Wrong gap")
    else:
        require(row["exit"] != 0, "Missing failure exit")
    return FAILURES[row["reason"]]


def compare(files, matrix):
    groups = "".join(sorted(matrix["groups"]))
    summary = {g: defaultdict(Counter) for g in groups}
    profiles = defaultdict(Counter)
    result = []
    for name, rows in files:
        paired = defaultdict(dict)
        for number, row in enumerate(rows, 1):
            state = verdict(row, matrix)
            group, case, engine, view = identity(row)
            profile = paired[(case, engine, view)]
            require(group not in profile, "Duplicate browser input in one report")
            lane = "先导" if case == "clients" else "场景"
            summary[group][lane][state] += 1
            profile[group] = (str(number), state, row.get("failure", ""), row.get("browser"))
        require(paired, "Empty report")
        for (case, engine, view), profile in sorted(paired.items()):
            versions = {v[3] for v in profile.values() if v[3]}
            require(len(versions) <= 1, "Different browser versions")
            present = "".join(sorted(profile))
            failures = "".join(g for g in present if profile[g][1] != "通过")
            category = "先导" if case == "clients" else "场景"
            profiles[category][(failures or "全过") if present == groups else "缺组"] += 1
            line = [name, case, engine, view, present, failures]
            for group in ORDER:
                line.extend(profile[group][:3] if group in profile else ("", "", ""))
            result.append(line)
    require(result, "No browser inputs")
    return result, summary, profiles


def read(folder, inputs):
    for path in sorted(folder.glob("*.jsonl")):
        if path.name == "exit-samples.jsonl":
            continue
        require(path == path.resolve() and re.fullmatch(r"[A-Za-z0-9-]+\.jsonl", path.name), "Wrong source")
        raw = path.read_bytes()
        require(raw.endswith(b"\n"), "Truncated file")
        inputs[path.name] = sha256(raw).hexdigest()
        yield path.name, map(json.loads, raw.splitlines())


def run(pins, folder, output):
    matrix, inputs = setup(folder, pins)
    rows, summary, profiles = compare(read(folder, inputs), matrix)
    output.mkdir()
    path = output / "profiles.tsv"
    table(
        path, "来源 场景 内核 视口 已测组 未通过组 " + " ".join(f"{g}行 {g}结果 {g}标签" for g in ORDER), rows
    )
    record = dict(
        batch=matrix["batch"],
        kind=matrix.get("kind", "matrix"),
        groups=matrix["groups"],
        pins=pins,
        inputs=inputs,
        rows=len(rows),
        results=summary,
        profiles=profiles,
        digest=digest(path),
    )
    (output / "summary.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    print(record["batch"], len(rows), json.dumps(profiles, ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pins", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    run(read_pins(args.pins), args.folder.absolute(), args.output)
