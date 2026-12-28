"""Compare FE0–10 with da458a80 by ID. Historical statuses never count as FE11 runs."""

import argparse
from collections import Counter, defaultdict
from datetime import date
from functools import cache
import json
from pathlib import Path
import re

from fe11_snapshot import (
    ARCHIVES,
    CURRENT,
    LIVE,
    PRODUCT,
    archive_digest,
    inventory_digest,
    progress_views,
    tables,
)
from matrix import BOOK, PROGRESS, ROOT, anchors, index, require
from owners import owner
from review_ledger import STATUSES


def changes(book, previous):
    """Cross-check all three current change logs, including repeated changes to one ID."""

    def additions(name):
        path = "changes/" + name + ".jsonl"
        current = (book / path).read_bytes()
        require(current.startswith(previous[path]), f"Changed historical log {path}")
        return list(map(json.loads, current[len(previous[path]) :].splitlines()))

    commits = additions("main-commits")
    verification = additions("verification")
    definitions = additions("definitions")
    require(
        len(commits) == len(verification) == 6 and commits[-1]["commit"] == PRODUCT, "Wrong product batches"
    )
    expected = [(r["commit"], k) for r in commits for k in r["changes"]]
    pairs = {(r["commit"], r["id"]) for r in definitions}
    checked = [(r["commit"], k) for r in verification for k in r["items"]]
    require(
        len(pairs) == len(expected) == len(checked) == len(definitions) == 74
        and pairs == set(expected) == set(checked)
        and all(r["kind"] == "修改" and r["reason"] for r in definitions)
        and all(r["verification"] and r["boundary"] for r in verification),
        "Unmatched definitions, product changes or checks",
    )
    by_id = defaultdict(list)
    for commit, key in expected:
        by_id[key].append(commit)
    require(Counter(key[0] for key in by_id) == {"F": 14, "W": 50}, "Wrong delta IDs")
    return dict(by_id)


def location(root, ref):
    match = re.fullmatch(
        r"((?:frontend|tests|scripts|backend|docs)/[^:]+)(?::([1-9]\d*)(?:-([1-9]\d*))?)?", ref
    )
    require(match, f"Invalid source {ref}")
    name, start, end = match.groups()
    file = root / name
    require(
        ".." not in Path(name).parts and file.is_file() and file.resolve().is_relative_to(root.resolve()),
        f"Missing source {ref}",
    )
    if start:
        require(
            int(start) <= int(end or start) <= len(file.read_bytes().splitlines()), f"Bad source range {ref}"
        )


@cache
def evidence_lines(path):
    return path.read_bytes().splitlines()


def verify_update(key, update, primary, features, root=ROOT):
    ev = update["evidence"]
    require(
        date.fromisoformat(update["date"]).isoformat() == update["date"]
        and re.fullmatch("[a-f0-9]{40}", update["commit"])
        and update["status"] in STATUSES
        and update["difference"].strip()
        and update["remaining"].strip()
        and isinstance(update["locations"], list)
        and update["locations"]
        and ev["features"] == features
        and (ev["owner"] == primary or re.fullmatch(r"FE11\.[1-9]\d*", ev["owner"]))
        and all(ev[k].strip() for k in ("input", "device", "python", "rust", "realDevice"))
        and isinstance(ev["environment"], list)
        and ev["environment"]
        and all(ev["environment"])
        and isinstance(ev["references"], list)
        and ev["references"],
        f"Invalid FE11 progress {key}",
    )
    for source in update["locations"]:
        location(root, source)
    proof = False
    for ref in ev["references"]:
        if re.fullmatch(r"frontend-fe11[\w.-]*\.md", ref):
            require((root / "docs/progress" / ref).is_file(), f"Missing report {ref}")
            continue
        match = re.fullmatch(r"(frontend-fe11[\w.-]*\.jsonl):([1-9]\d*)", ref)
        require(match, f"Invalid proof reference {key} {ref}")
        name, line = match.groups()
        records = evidence_lines(root / "docs/progress" / name)
        require(int(line) <= len(records), f"Missing proof row {key} {ref}")
        row = json.loads(records[int(line) - 1])
        require(
            row["id"] == key
            and row["commit"] == update["commit"]
            and row["status"] == update["status"]
            and isinstance(row["checks"], list)
            and row["checks"]
            and all(row["checks"]),
            f"Wrong FE11 evidence {key} {ref}",
        )
        proof = True
    require(proof or update["status"] != "已验证通过", f"Missing runtime evidence {key}")


def interaction(item, progress, updates):
    key = item["id"]
    path, anchor = progress["definition"].split("#")
    require(anchor == key.lower() and anchor in anchors(PROGRESS.parent / path), f"Missing W anchor {key}")
    require(item.get("life", "生效") == progress["life"], f"Review changed lifecycle {key}")
    if progress["life"] == "已替换":
        return {"features": progress["features"], "successors": item["successors"]}
    for update in updates:
        verify_update(key, update, owner(key, item), progress["features"])
    last = progress["updates"][-1]
    return {
        "features": progress["features"],
        "historical": {"status": last["status"], "commit": last["commit"]},
        "current": updates[-1] if updates else None,
    }


def compare(required=False):
    require(inventory_digest(BOOK) == LIVE, "Expected da458a80 inventory")
    require(archive_digest(ROOT / "docs") == ARCHIVES, "FE0–10 archive changed")
    previous = tables(BOOK)
    delta = changes(BOOK, previous)
    historical, appended = progress_views(PROGRESS)
    progress = index(historical)
    results = {}
    changed = set()
    for name, old in previous.items():
        if not name.startswith(("features/", "interactions/")):
            continue
        before = index(map(json.loads, old.splitlines()))
        after = index(map(json.loads, (BOOK / name).read_bytes().splitlines()))
        require(before.keys() == after.keys(), f"Review new or deleted IDs in {name}")
        for key, item in after.items():
            require(key not in results, f"Duplicate ID {key}")
            row = {"id": key, "name": item["name"], "products": delta.get(key, [])}
            if before[key] != item:
                changed.add(key)
                row["changes"] = {
                    k: {"before": v, "after": item[k]} for k, v in before[key].items() if v != item[k]
                }
            if key.startswith("F"):
                require(
                    key.lower() in anchors((BOOK / name).with_suffix(".md")), f"Missing feature anchor {key}"
                )
                row["interactions"] = []
            else:
                row.update(interaction(item, progress[key], appended.get(key, [])))
            results[key] = row
    require(changed == delta.keys(), "Mismatch between actual changes and change log")

    active = link_features(results, progress)
    missing = (active & changed) - appended.keys()
    require(not required or not missing, f"Missing FE11 delta progress: {sorted(missing)}")
    return results


def link_features(results, progress):
    def ids(prefix):
        return {key for key in results if key.startswith(prefix)}

    def records(name):
        return index(map(json.loads, (BOOK / name).read_bytes().splitlines()))

    links = records("mappings/interaction-feature.jsonl")
    independent = records("mappings/independent.jsonl")
    require(ids("F") == records("acceptance/feature.jsonl").keys() and len(ids("F")) == 1442, "Wrong F set")
    require(
        ids("W") == links.keys() == progress.keys() == records("acceptance/interaction.jsonl").keys()
        and len(links) == 7158,
        "Wrong W set",
    )
    active = {key for key in links if "current" in results[key]}
    require(len(active) == 7152, "Wrong active W set")
    for key, link in links.items():
        targets = results[key]["features"]
        require(
            link["features"] == targets and targets and len(set(targets)) == len(targets),
            f"Wrong F links {key}",
        )
        if key in active:
            for target in targets:
                results[target]["interactions"].append(key)
        else:
            follow = results[key]["successors"]
            require(
                follow == progress[key]["acceptance"]["follow"] and set(follow) <= active,
                f"Invalid successors {key}",
            )
    require(
        {key for key in ids("F") if not results[key]["interactions"]} == independent.keys(),
        "Independent F mismatch",
    )
    return active


def summary(results):
    rows = list(results.values())
    active = [r for r in rows if "current" in r]
    latest = [r["current"] for r in active if r["current"]]
    return {
        "inventory": CURRENT,
        "product": PRODUCT,
        "features": sum("interactions" in r for r in rows),
        "active": len(active),
        "retired": sum("successors" in r for r in rows),
        "changed": Counter(r["id"][0] for r in rows if r["products"]),
        "missingDelta": sum(bool(r["products"]) and not r["current"] for r in active),
        "unreviewed": len(active) - len(latest),
        "latestByCommit": Counter(u["commit"] for u in latest),
        "recordedFE11": Counter(u["status"] for u in latest),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", help="One F or W, with successor IDs for replaced W")
    parser.add_argument("--delta", action="store_true", help="Only changed definitions")
    parser.add_argument(
        "--require-delta", action="store_true", help="Fail for any changed W without FE11 progress"
    )
    parser.add_argument("--jsonl", action="store_true", help="Emit per-ID comparisons and evidence")
    args = parser.parse_args()
    results = compare(args.require_delta)
    selected = [
        r for k, r in results.items() if (not args.id or args.id == k) and (not args.delta or r["products"])
    ]
    if not selected:
        parser.error("No matching F/W entry")
    if args.id or args.jsonl:
        for item in selected:
            print(json.dumps(item, ensure_ascii=False))
    else:
        print(json.dumps(summary({r["id"]: r for r in selected}), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
