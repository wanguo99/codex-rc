"""Append audited FE12.6 results to a private copy or verify the published pair.

Each result records a human verdict and explicit evidence, never a derived
pass. The original FE11 reader still verifies FE0–10 after this projection.
"""

import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from fe11_baseline import require
from fe11_snapshot import CURRENT, encoded

PROOF = "frontend-fe12-results.jsonl"
STAGE = "FE12.6"
# 0811b40ddc0f66ff140390f69662b10f91b983ac:docs/progress/frontend.jsonl
BASE_DIGEST = "59ed0106fdd914513fbcb16c4fc1c488d8545b48943467292f7e668ff850ef08"
FIELDS = {
    "id",
    "status",
    "commit",
    "date",
    "evidence",
    "environment",
    "python",
    "rust",
    "difference",
    "remaining",
}


def text(value):
    return isinstance(value, str) and value.strip()


def results(data, root):
    from fe11_current import location
    from review_ledger import STATUSES

    rows = {}
    for number, line in enumerate(data.splitlines(keepends=True), 1):
        r = json.loads(line)
        require(isinstance(r, dict) and encoded(r) == line and set(r) == FIELDS, f"Invalid {PROOF}:{number}")
        key = r["id"]
        require(
            all(text(r[k]) for k in FIELDS - {"environment", "evidence"}), f"Missing result data at {number}"
        )
        require(re.fullmatch(r"W\d{2}-\d{3}", key) and key not in rows, f"Invalid or duplicate {key}")
        require(
            re.fullmatch(r"[0-9a-f]{40}", r["commit"])
            and r["status"] in STATUSES
            and date.fromisoformat(r["date"]).isoformat() == r["date"],
            f"Invalid verdict {key}",
        )
        for field in ("environment", "evidence"):
            items = r[field]
            require(
                isinstance(items, list) and items and all(map(text, items)) and len(items) == len(set(items)),
                f"Bad {field} {key}",
            )
        for ref in r["evidence"]:
            require(
                ":" in ref
                and ref.split(":")[0] not in (f"docs/progress/{PROOF}", "docs/progress/frontend.jsonl"),
                f"Bad evidence {key}",
            )
            location(root, ref)
        rows[key] = (number, r)
    require(rows, f"Empty {PROOF}")
    return rows


def update(item, number, record):
    require(item["life"] == "生效", f"Inactive {item['id']}")
    return dict(
        date=record["date"],
        inventoryCommit=CURRENT,
        commit=record["commit"],
        status=record["status"],
        locations=record["evidence"],
        difference=record["difference"],
        remaining=record["remaining"],
        evidence=dict(
            stage=STAGE,
            owner=STAGE,
            features=item["features"],
            input="隔离合成输入",
            device="按证据所列浏览器及视口",
            python=record["python"],
            rust=record["rust"],
            realDevice="未测",
            environment=record["environment"],
            references=[f"{PROOF}:{number}"],
            sha256=sha256(encoded(record)).hexdigest(),
        ),
    )


def project(data, rows, *, append):
    """Reconstruct either view. Only an exact terminal update may differ."""
    pending = rows.copy()
    digest = sha256()
    output = bytearray()
    for line in data.splitlines(keepends=True):
        item = json.loads(line)
        key = item["id"]
        old = new = line
        if key in pending:
            expected = update(item, *pending.pop(key))
            require(encoded(item) == line, f"Noncanonical progress {key}")
            if append:
                item["updates"].append(expected)
                new = encoded(item)
            else:
                require(
                    item["updates"] and encoded(item["updates"].pop()) == encoded(expected),
                    f"Invalid {STAGE} suffix {key}",
                )
                old = encoded(item)
        digest.update(old)
        output.extend(new if append else old)
    require(not pending, f"Unknown IDs {sorted(pending)}")
    require(digest.hexdigest() == BASE_DIGEST, "0811b40d frontend.jsonl changed")
    return bytes(output)


def fe11_bytes(path):
    """Preserve standalone FE11 exports, including the original unit fixtures."""
    source = path.with_name(PROOF)
    data = path.read_bytes()
    if not source.exists():
        return data
    from matrix import ROOT

    return project(data, results(source.read_bytes(), ROOT), append=False)


def main():
    from matrix import ROOT, PROGRESS
    from fe11_snapshot import progress_views

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, help="Compact UTF-8 JSONL for a new private export")
    parser.add_argument("--output", type=Path, help="New directory, never overwrites tracked progress")
    args = parser.parse_args()
    require(bool(args.results) == bool(args.output), "Supply both --results and --output or neither")
    source = args.results or PROGRESS.with_name(PROOF)
    proof = source.read_bytes()
    rows = results(proof, ROOT)
    path = PROGRESS
    if args.output:
        published = PROGRESS.with_name(PROOF)
        if published.exists():
            require(proof.startswith(published.read_bytes()), "Existing FE12 results are append-only")
        data = project(fe11_bytes(PROGRESS), rows, append=True)
        args.output.mkdir(mode=0o700)
        path = args.output / PROGRESS.name
        path.write_bytes(data)
        path.with_name(PROOF).write_bytes(proof)
    progress_views(path)
    print(
        json.dumps(
            dict(stage=STAGE, previous=BASE_DIGEST, counts=Counter(r["status"] for _, r in rows.values())),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
