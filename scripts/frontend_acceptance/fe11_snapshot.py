"""Read FE0–10 exactly as recorded, without requiring Git at test time.

The inverse changes only contain old values for changed fields. To check them
in a full checkout, run this script from the repository root with --git.
"""

import argparse
from collections import defaultdict
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from fe11_baseline import BASE, INVENTORY, require
from fe11_delta import SITES, original_sites

CURRENT = "da458a803aaf7f6df15401a7d52d39b51d5a1ed5"
PRODUCT = "d2da14d917715d34221e4a256170fbf2d854653e"
PREVIOUS = Path(__file__).with_name("fe11_previous.jsonl")
# Digests of the original matrix inputs and the complete post-sync inventory.
TABLES = "5a54649896c5795269d2f8dff9dd2eee9953b10e4bbba80ea78e98b96bd557f3"
LEDGER = "cf90aa48c236ae3bafe936811f8884959c0a00b9272b136d55303fd7c7701525"
ARCHIVES = "7f28a69f877fc30577f94d38e0891ebdfe732a46342120f6660c440a981d6297"
LIVE = "e08f8d80f5c6af4eeba63169bcb179ce0d722099ac9d6ff675a79412a5770ed6"
PATTERNS = (
    "baseline.json",
    "features/F*.jsonl",
    "interactions/W*.jsonl",
    "acceptance/interaction.jsonl",
    "acceptance/feature.jsonl",
    "mappings/interaction-feature.jsonl",
    "mappings/independent.jsonl",
    "contracts/web.jsonl",
    "contracts/interfaces.jsonl",
    "evidence/runtime/web.jsonl",
    "evidence/runtime/anchors.jsonl",
    "changes/verification.jsonl",
    "changes/main-commits.jsonl",
    "changes/definitions.jsonl",
)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def digest(files):
    result = sha256()
    for name, data in files:
        result.update(name.encode() + b"\0" + sha256(data).digest())
    return result.hexdigest()


def names(book):
    return sorted(path.relative_to(book).as_posix() for pattern in PATTERNS for path in book.glob(pattern))


def inventory_digest(book):
    return digest(
        (p.relative_to(book).as_posix(), p.read_bytes()) for p in sorted(book.rglob("*")) if p.is_file()
    )


def archive_digest(docs):
    # A full-history audit also checks source locations and run provenance.
    paths = [docs / "progress" / f"frontend-{name}.jsonl" for name in ("baseline", "delta")]
    paths += list((docs / "progress").glob("frontend-fe[1-9].jsonl"))
    paths += list((docs / "progress").glob("frontend-fe1-rust.jsonl"))
    paths += list((docs / "progress").glob("frontend-fe10-*.jsonl"))
    paths += [p for p in (docs / "web-feature-inventory/tests").rglob("*") if p.is_file()]
    return digest((p.relative_to(docs).as_posix(), p.read_bytes()) for p in sorted(paths))


def restore(data, changes):
    if not changes:
        return data
    rows = data.splitlines(keepends=True)
    for change in changes:
        if "keep" in change:
            rows = rows[: change["keep"]]
        else:
            i = change["line"] - 1
            row = json.loads(rows[i])
            require(row.get("id", row.get("路径")) == change["id"], "Wrong historical row")
            rows[i] = encoded(row | change["previous"])
    return b"".join(rows)


@cache
def tables(book):
    reverse = defaultdict(list)
    for line in PREVIOUS.read_text().splitlines():
        change = json.loads(line)
        reverse[change["table"]].append(change)
    result = {name: restore((book / name).read_bytes(), reverse.pop(name, ())) for name in names(book)}
    require(not reverse and digest(result.items()) == TABLES, "FE0–10 table content differs")
    return result


def progress_views(path):
    """Keep the original row intact, returning only the appended FE11 updates separately."""
    frozen = []
    appended = {}
    checksum = sha256()
    with path.open("rb") as stream:
        for line in stream:
            item = json.loads(line)
            key = item["id"]
            prefix = []
            later = []
            stages = set()
            for update in item["updates"]:
                stage = update["evidence"]["stage"]
                if not stage.startswith("FE11."):
                    require(not later, f"{key} progress is not append-only")
                    prefix.append(update)
                    continue
                require(re.fullmatch(r"FE11\.[1-9]\d*", stage) and stage not in stages, f"{key} bad stage")
                require(
                    item["life"] == "生效" and update["inventoryCommit"] == CURRENT, f"{key} wrong inventory"
                )
                stages.add(stage)
                later.append(update)
            if later:
                require(encoded(item) == line, f"{key} expected compact JSONL")
                appended[key] = later
                item["updates"] = prefix
                line = encoded(item)
            checksum.update(line)
            frozen.append(item)
    require(checksum.hexdigest() == LEDGER, "Historical frontend.jsonl changed")
    return frozen, appended


def revision(commit, name):
    return subprocess.check_output(["git", "show", f"{commit}:docs/product-inventory/{name}"])


def inverse(book):
    """Generate previous fields exclusively from the two pinned Git revisions."""
    for name in names(book):
        old = revision(INVENTORY, name)
        new = revision(CURRENT, name)
        if old == new:
            continue
        require(name.endswith(".jsonl"), f"Review changed format {name}")
        before = old.splitlines()
        after = new.splitlines()
        require(len(after) >= len(before), f"Review deleted rows {name}")
        if len(after) > len(before):
            yield {"table": name, "keep": len(before)}
        for n, (left, right) in enumerate(zip(before, after), 1):
            if left == right:
                continue
            a, b = json.loads(left), json.loads(right)
            key = a.get("id", a.get("路径"))
            require(key and key == b.get("id", b.get("路径")) and list(a) == list(b), f"Review {name}:{n}")
            previous = {k: v for k, v in a.items() if b[k] != v}
            yield {"table": name, "line": n, "id": key, "previous": previous}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git", action="store_true", help="compare restored bytes with pinned Git objects")
    parser.add_argument("--inverse", action="store_true", help="print a fresh inverse for review")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    book = root / "docs/product-inventory"
    if args.inverse:
        for item in inverse(book):
            print(encoded(item).decode(), end="")
        return
    require(inventory_digest(book) == LIVE, "Current inventory differs")
    require(archive_digest(root / "docs") == ARCHIVES, "Historical evidence differs")
    rows, _ = progress_views(root / "docs/progress/frontend.jsonl")
    inputs = tables(book)
    if args.git:
        for name, data in inputs.items():
            require(revision(INVENTORY, name) == data, f"Wrong FE0 source {name}")
            require(revision(CURRENT, name) == (book / name).read_bytes(), f"Wrong live source {name}")
        require(json.loads(SITES.read_text()) == dict(original_sites()), "Stale FE0 assertion index")
        original = subprocess.check_output(["git", "show", BASE + ":docs/progress/frontend.jsonl"])
        require(original == b"".join(map(encoded, rows)), "Wrong historical ledger")
        require(PREVIOUS.read_bytes() == b"".join(map(encoded, inverse(book))), "Stale inverse")
    print(f"FE0–10 {len(inputs)} tables, {len(rows)} ledger entries. Git comparison: {args.git}")


if __name__ == "__main__":
    main()
