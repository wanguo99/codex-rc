"""Rebuild the FE12 follow-up list from the pinned FE11 evidence, without assigning new verdicts."""

import argparse
from collections import Counter
import json
import subprocess

from fe11_snapshot import CURRENT, LIVE, inventory_digest
from matrix import BOOK, ROOT, index, require

BASE = "0811b40ddc0f66ff140390f69662b10f91b983ac"
ENGINES = {"chromium", "firefox", "webkit"}


def frozen(name):
    content = subprocess.check_output(["git", "show", f"{BASE}:docs/progress/{name}.jsonl"], cwd=ROOT)
    return list(map(json.loads, content.splitlines()))


def review():
    require(inventory_digest(BOOK) == LIVE, "Product inventory changed")
    items = index(
        json.loads(raw)
        for path in sorted((BOOK / "interactions").glob("*.jsonl"))
        for raw in path.read_bytes().splitlines()
    )
    ledger = index(frozen("frontend"))
    header, *results = frozen("frontend-fe11-results")
    require(ledger.keys() == items.keys() and header["inventory"] == CURRENT, "Different interaction set")
    proofs = {(r["id"], r["commit"]): r for r in results}
    require(len(proofs) == len(results) == 7155, "Incomplete FE11 proof")
    services = frozen("frontend-fe11-services")
    for key, item in items.items():
        entry = ledger[key]
        if entry["life"] != "生效":
            require(set(item["successors"]) <= ledger.keys(), key)
            continue
        update = entry["updates"][-1]
        proof = proofs[key, update["commit"]]
        status = update["status"]
        require(status == proof["status"] and update["inventoryCommit"] == CURRENT, key)
        if status == "已验证通过":
            continue
        web = proof.get("web", {})
        missing = sorted(e for e in ENGINES if not web.get(e) or "review" in web[e])
        review = sorted({why for r in web.values() for why in r.get("review", [])})
        observed = {}
        for group in "BD":
            direct = proof.get("service", {}).get(group, {}).get("direct", [])
            engines = set()
            for line in direct:
                r = services[line - 1]
                require(key in r[group]["direct"], f"{key} wrong {group} reference")
                engines.add(r["engine"])
            observed[group] = sorted(engines)
        if status == "存在功能差距":
            task = "recheck-rust"
        elif status == "仅静态核对":
            task = "assert-result"
        elif (
            not web or proof.get("delta") or key in {"W18-471", "W18-654", "W19-700"} or "conflict" in review
        ):
            task = "special"
        elif missing:
            task = "isolate-assertion" if review == ["shared"] else "replay-browser"
        else:
            task = "reconcile-service"
        yield dict(
            id=key,
            features=entry["features"],
            name=item["name"],
            task=task,
            status=status,
            transport=item["transport"],
            missingWeb=missing,
            review=review,
            directService=observed,
            reason=update["remaining"],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jsonl", action="store_true")
    parser.add_argument("--id", action="append")
    args = parser.parse_args()
    rows = list(review())
    require(
        Counter(r["status"] for r in rows) == {"部分验证": 2677, "仅静态核对": 117, "存在功能差距": 14},
        "Unexpected backlog",
    )
    if args.id:
        rows = [r for r in rows if r["id"] in args.id]
        require({r["id"] for r in rows} == set(args.id), "Unknown or already verified ID")
    if args.jsonl or args.id:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    else:
        print(Counter(r["task"] for r in rows))
        print(Counter((r["id"][:3], r["task"]) for r in rows).most_common(12))


if __name__ == "__main__":
    main()
