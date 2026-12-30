"""Show every D-only mismatch on the intersection of all four independent inputs."""

import argparse
from collections import Counter
import csv
from itertools import product
import json
from pathlib import Path

from batch import ROOT, require
from observations import NUMBERS
from pair_review import STATES
from scripts.build.common import digest

GROUPS = "ABCD"


def summarize(rows, archive=False):
    counts = Counter()
    only_d = []
    seen = set()
    excluded = Counter()
    for line, row in enumerate(rows, 2):
        key = tuple(row[k] for k in (("输入", "内核") if archive else ("来源", "场景", "内核", "视口")))
        require(key not in seen, "Repeated source input")
        seen.add(key)
        selected = row["选取组" if archive else "已测组"]
        state = [row[g + "结果"].split("|") for g in GROUPS]
        expected = ("观察", "失败") if archive else STATES
        require(
            selected and "".join(g for g, q in zip(GROUPS, state, strict=True) if q != ["—"]) == selected,
            "Incomplete side",
        )
        for q in state:
            if q == ["—"]:
                continue
            require(set(q) <= set(expected), "Unknown outcome")
            require(len(q) == 1 or (archive and q[:-1] == ["失败"] * (len(q) - 1)), "Unexpected follow-up")
        if selected != GROUPS:
            excluded[selected] += 1
            continue
        pattern = "".join(g for g, q in zip(GROUPS, state, strict=True) if q[-1] != expected[0]) or "none"
        counts[pattern] += 1
        if pattern == "D":
            lookup = {"line": line, "key": key, "source": {g: row[g + "行"] for g in GROUPS}}
            if not archive:
                require(row["D异常行"] != "—", "Missing exception")
                lookup.update(exception=int(row["D异常行"]), links=row["D关联行"])
            only_d.append(lookup)
    require(sum(counts.values()) + sum(excluded.values()) == len(seen), "Unaccounted input")
    all_counts = {
        "".join(k for k, b in zip(GROUPS, bits, strict=True) if b) or "none": 0
        for bits in product((False, True), repeat=4)
    }
    return dict(
        rows=len(seen),
        excluded=excluded,
        compared=sum(counts.values()),
        failedGroups=all_counts | dict(counts),
        onlyD=only_d,
    )


def read(folder, name, sha):
    path = folder / name
    require(path == path.resolve() and digest(path) == sha, "Changed source table")
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def build(n):
    base = ROOT / "docs/comparison" / n
    pair = base / "pairs/review"
    archive = base / "groups"
    stats = json.loads((pair / "summary.json").read_bytes())
    scope = json.loads((archive / "summary.json").read_bytes())
    require(
        stats["number"] == scope["number"] == n and stats["batch"] == scope["batch"] == NUMBERS[n],
        "Mixed batches",
    )
    require(not stats["draft"] and not stats["missing"], "Partial comparison")
    official = "001" if n == "001" else "正式"
    cases = read(pair, "cases.tsv", stats["tables"]["cases.tsv"]["sha256"])
    require(len(cases) == stats["tables"]["cases.tsv"]["rows"], "Missing rows")
    exceptions = read(pair, "exceptions.tsv", stats["tables"]["exceptions.tsv"]["sha256"])
    browser = summarize(cases)
    for item in browser["onlyD"]:
        line = item["line"]
        case = cases[line - 2]
        exception = exceptions[item["exception"] - 2]
        require(
            exception["组"] == "D"
            and exception["profiles行"] == case["profiles行"]
            and exception["场景"] == case["场景"],
            "Wrong exception",
        )
        item.update(scope=case["范围"], failure=case["D结果"], issue=exception["问题范围"])
    primary = summarize([r for r in cases if r["范围"] == official])
    primary["onlyD"] = [r for r in browser["onlyD"] if r["scope"] == official]
    require(len(primary["onlyD"]) == primary["failedGroups"]["D"], "Wrong primary D count")
    jobs = summarize(read(archive, "archive-inputs.tsv", scope["sha256"]["archive-inputs.tsv"]), True)
    require(
        jobs["compared"] == 2271 and jobs["excluded"] == {"AB": 285, "CD": 12}, "Changed archive selection"
    )
    return dict(
        number=n,
        batch=stats["batch"],
        pairs=digest(pair / "summary.json"),
        coverage=digest(archive / "summary.json"),
        primary=primary,
        allBrowser=browser,
        archiveLatest=jobs,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("number", choices=tuple(NUMBERS))
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    result = build(args.number)
    with args.output.open("x") as output:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2), file=output)
    for key in ("primary", "allBrowser", "archiveLatest"):
        part = result[key]
        print(key, part["compared"], part["failedGroups"])
