"""Reproduce FE0–10. Use fe11_current.py to inspect the live definitions and subsequent progress."""

import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re
import sys

from fe11_snapshot import progress_views
from fe13_inventory import history_tables as tables
from owners import OWNERS, owner

ROOT = Path(__file__).resolve().parents[2]
BOOK = ROOT / "docs/product-inventory"
PROGRESS = ROOT / "docs/progress/frontend.jsonl"
INVENTORY = "96bfb9827022a14cb3f346e90b5b1b418ddf2cd9"
EXPECTED = [(310, 3), (1223, 90), (590, 25), (836, 29), (654, 4), (872, 9), (954, 5), (1037, 107), (676, 36)]
HISTORY = "docs/web-feature-inventory/tests/"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(pattern):
    if pattern == "../progress/frontend.jsonl":
        yield from progress_views(PROGRESS)[0]
        return
    for path in sorted(BOOK.glob(pattern)):
        data = (
            path.read_bytes()
            if pattern == "../progress/frontend-delta.jsonl"
            else tables(BOOK)[path.relative_to(BOOK).as_posix()]
        )
        for line in data.splitlines():
            yield json.loads(line)


def index(records):
    result = {}
    for row in records:
        key = row["id"]
        require(key not in result, f"Duplicate id {key}")
        result[key] = row
    return result


@lru_cache(None)
def anchors(path):
    return set(re.findall(r'id="([^"]+)"', path.read_text(encoding="utf8")))


def classify(entry, progress, acceptance):
    reasons = sorted(set(entry["transport"] + entry["requires"]) & {"H114", "H016"})
    if acceptance.get("delta"):
        reasons.append("delta")
    if acceptance.get("review"):
        reasons.append("review")
    if progress.get("pairedCheck"):
        reasons.append("paired")
    return reasons + progress["issues"]


def matrix():
    definitions = index(read("interactions/W*.jsonl"))
    acceptance = index(read("acceptance/interaction.jsonl"))
    features = index(read("features/F*.jsonl"))
    mapping = index(read("mappings/interaction-feature.jsonl"))
    progress = index(read("../progress/frontend.jsonl"))
    operations = index(read("contracts/web.jsonl"))
    routes = {r["方法"] + " " + r["路径"]: r["Rust 路由分类"] for r in read("contracts/interfaces.jsonl")}
    runtime = list(read("evidence/runtime/web.jsonl"))
    evidence = index(r for r in runtime if "id" in r)
    kinds = index(r for r in read("evidence/runtime/anchors.jsonl") if "id" in r)
    delta = {key for r in read("changes/verification.jsonl") for key in r["items"] if key.startswith("W")}
    expected = {
        f"W{domain:02d}-{n:03d}" for domain, (_, last, _) in OWNERS.items() for n in range(1, last + 1)
    }
    require(
        definitions.keys() == progress.keys() == acceptance.keys() == mapping.keys() == expected,
        "W sets differ",
    )
    require(len(operations) == 140 and len(features) == 1442, "Review contract or feature baseline")
    result = []
    for key, record in sorted(progress.items()):
        d = definitions[key]
        a = acceptance[key]
        require(record["inventoryCommit"] == INVENTORY, f"{key} inventory changed")
        require(record["acceptance"] == {k: v for k, v in a.items() if k != "id"}, f"{key} stale acceptance")
        path, anchor = record["definition"].split("#")
        require(
            anchor == key.lower() and anchor in anchors(PROGRESS.parent / path), f"{key} broken definition"
        )
        require(d.get("life", "生效") == record["life"], f"{key} lifecycle mismatch")
        if record["life"] == "已替换":
            require(
                a["follow"] == d["successors"] and all(progress[x]["life"] == "生效" for x in a["follow"]),
                f"{key} successors",
            )
            continue
        require(record["life"] == "生效" and record["scope"] == d["scope"], f"{key} invalid scope")
        require(
            all(
                d[x]
                for x in (
                    "name",
                    "screen",
                    "trigger",
                    "when",
                    "access",
                    "result",
                    "otherwise",
                    "sources",
                    "checks",
                )
            ),
            f"{key} missing test inputs",
        )
        fs = record["features"]
        require(
            fs and fs == mapping[key]["features"] and set(fs) <= features.keys(), f"{key} feature mismatch"
        )
        ops = sorted(set(d["transport"] + d["requires"]))
        require(set(ops) <= operations.keys(), f"{key} undefined operation")
        rust = {x: routes[operations[x]["transport"][0]] for x in ops if x.startswith("H")}
        if any(x.startswith("T") for x in ops):
            rust["terminal"] = "未启用"
        if any(x.startswith("E") for x in ops):
            rust["events"] = "按事件核对"
        require(bool(a.get("delta")) == (key in delta), f"{key} delta mismatch")
        checks = {}
        for kind, label in (
            ("assertions", "断言"),
            ("conditions", "条件"),
            ("driver", "驱动"),
            ("relatedPython", "Python"),
        ):
            for vid in a.get(kind, []):
                ref = evidence[vid]
                if kind != "relatedPython":
                    require(
                        kinds[vid]["kind"] == label and kinds[vid]["actual"] == ref["source"],
                        f"{key} {vid} wrong batch",
                    )
                checks[vid] = [label, ref["source"]]
        text = " ".join(
            d[k] for k in ("screen", "name", "trigger", "when", "access", "result", "otherwise", "boundary")
        )
        result.append(
            {
                "id": key,
                "owner": owner(key, d),
                "features": fs,
                "definition": record["definition"],
                "priority": classify(d, record, a),
                "scope": d["scope"],
                "boundary": d["boundary"],
                "devices": ["desktop", "mobile"]
                if not re.search("手机|移动端", text)
                else ["mobile", "desktop"],
                "python": "按定义核验",
                "rust": rust,
                "transport": d["transport"],
                "requires": d["requires"],
                "case": {
                    k: d[k] for k in ("screen", "name", "trigger", "when", "access", "result", "otherwise")
                },
                "baselineSources": d["sources"],
                "checks": d["checks"],
                "historyOnly": all(x.startswith(HISTORY) for x in d["checks"]),
                "baseline": {
                    "verdict": a["verdict"],
                    "scope": a["scope"],
                    "batch": a.get("revision", runtime[0]["base"]),
                    "references": checks,
                },
                "current": (record["updates"] or [record["implementation"]])[-1],
            }
        )
    return result


def validate(rows):
    require(len(rows) == 7152 and len({f for r in rows for f in r["features"]}) == 942, "Missing W or F")
    require(sum(r["historyOnly"] for r in rows) == 4762, "Review historical test links")
    require(sum(bool(r["priority"]) for r in rows) == 250, "Priority set drift")
    require(sum(r["devices"][0] == "mobile" for r in rows) == 1162, "Mobile definition drift")
    for i, expected in enumerate(EXPECTED, 1):
        group = [r for r in rows if r["owner"].startswith(f"FE{i}.")]
        require(
            (len(group), sum(r["baseline"]["verdict"] == "部分验证" for r in group)) == expected,
            f"FE{i} count mismatch",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--priority", action="store_true")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--owner", help="FE2 or FE2.3")
    parser.add_argument("--id", help="W, F, H, E, T or P number")
    parser.add_argument("--jsonl", action="store_true", help="write selected cases to stdout")
    args = parser.parse_args()
    rows = matrix()
    validate(rows)
    selected = [
        r
        for r in rows
        if (not args.priority or r["priority"])
        and (not args.partial or r["baseline"]["verdict"] == "部分验证")
        and (not args.owner or args.owner in (r["owner"], r["owner"].split(".")[0]))
        and (not args.id or args.id in [r["id"], *r["features"], *r["transport"], *r["requires"]])
    ]
    if not selected:
        sys.exit("No matching active interaction")
    if args.jsonl:
        for row in selected:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    else:
        print(len(selected), "W", len({x for r in selected for x in r["features"]}), "F")
        print(" ".join(f"{k}={v}" for k, v in sorted(Counter(r["owner"] for r in selected).items())))
        print(
            "priority",
            sum(bool(r["priority"]) for r in selected),
            "history-only",
            sum(r["historyOnly"] for r in selected),
        )
        print("baseline", dict(Counter(r["baseline"]["verdict"] for r in selected)))
        print("branch", dict(Counter(r["current"]["status"] for r in selected)))


if __name__ == "__main__":
    main()
