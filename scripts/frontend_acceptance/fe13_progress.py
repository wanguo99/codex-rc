"""Check that FE13 only appends explicitly selected observations to the W ledger."""

import argparse
from collections import defaultdict
from datetime import date
import json
import re

from fe11_baseline import git, index, require, tree
from fe11_snapshot import encoded
from fe13_inventory import checkout_inventory
from fe13_mapping import EXPORT
from fe13_mapping_results import results_by_id
from fe13_mapping_sources import HISTORY
from matrix import PROGRESS

RUNS = PROGRESS.with_name("frontend-fe13-results.jsonl")


def observation(n, row, item):
    stage = row["publish"]
    require(
        re.fullmatch(r"FE13\.(?:[4-9]|1[0-6])(?:\.[a-zA-Z0-9]+)?", stage)
        and "stage" in item
        and row["group"] in {"B", "rust-mock"},
        f"Invalid frontend update {row['id']}:{stage}",
    )
    paths = row["locations"]
    require(
        paths
        and len(paths) == len(set(paths))
        and all(p.startswith("rust-frontend/") and p in tree(row["commit"]) for p in paths),
        f"Missing candidate locations {row['id']}",
    )
    require(bool(row["device"].strip()), "Specify viewport or test scope")
    return dict(
        date=date.fromisoformat(row["date"]).isoformat(),
        inventoryCommit=checkout_inventory(row["commit"]),
        commit=row["commit"],
        status=row["status"],
        locations=paths,
        difference=row["actual"],
        remaining=row["remaining"],
        evidence=dict(
            stage=stage,
            owner=item["stage"],
            features=item["features"],
            input=row["input"],
            device=row["device"],
            python=f"B 组 {row['backend']}" if row["group"] == "B" else "模拟接口",
            rust="待独立联调",
            realDevice="未测",
            environment=row["environment"],
            references=[f"{RUNS.name}:{n}"],
        ),
    )


def project(original, current, additions):
    require(len(original) == len(current), "Unexpected W count")
    rows = []
    changed = 0
    for base, now in zip(original, current, strict=True):
        key = base["id"]
        updates = additions.get(key, [])
        accept = len(now["updates"]) - len(base["updates"])
        require(
            0 <= accept <= len(updates) and now == base | {"updates": base["updates"] + updates[:accept]},
            f"Refusing to rewrite previous observations for {key}",
        )
        require(
            len({u["evidence"]["stage"] for u in updates}) == len(updates)
            and (not updates or base["life"] == "生效"),
            f"Repeated or retired update {key}",
        )
        rows.append(now | {"updates": base["updates"] + updates})
        changed += int(accept != len(updates))
    require(additions.keys() <= {r["id"] for r in rows}, "Unknown update")
    return rows, changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--append", action="store_true", help="Append published rows after validation")
    args = parser.parse_args()
    available = index(map(json.loads, EXPORT.read_bytes().splitlines()))
    results_by_id(RUNS, available)
    additions = defaultdict(list)
    for n, raw in enumerate(RUNS.read_bytes().splitlines(), 1):
        row = json.loads(raw)
        if "publish" in row:
            additions[row["id"]].append(observation(n, row, available[row["id"]]))
    original = [
        json.loads(line) for line in git("show", HISTORY + ":docs/progress/frontend.jsonl").splitlines()
    ]
    current = [json.loads(line) for line in PROGRESS.read_bytes().splitlines()]
    updates, changed = project(original, current, additions)
    if args.append and changed:
        require(b"".join(map(encoded, current)) == PROGRESS.read_bytes(), "Unexpected ledger formatting")
        PROGRESS.write_bytes(b"".join(map(encoded, updates)))
    else:
        require(not changed, f"{changed} pending W updates")
    print(f"Checked {len(current)} W records, {len(additions)} with FE13 observations, appended to {changed}")


if __name__ == "__main__":
    main()
