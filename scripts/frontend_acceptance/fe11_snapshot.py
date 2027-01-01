"""Read FE0–10 exactly as recorded, without requiring Git at test time.

Restore the first FE11 sync from the next sync's recorded prior values, then
apply the original FE0–10 inverse. Use --git to compare all three inventory
trees, the recorded product sources and the historical progress ledger.
"""

import argparse
from collections import defaultdict
from functools import cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess

from fe11_baseline import BASE, INVENTORY, require, tree
from fe11_delta import SITES, original_sites

FIRST = "da458a803aaf7f6df15401a7d52d39b51d5a1ed5"
FIRST_PRODUCT = "d2da14d917715d34221e4a256170fbf2d854653e"
CURRENT = "9b68fa976d734ff71ae3ac42d74d9a41b14510c9"
PRODUCT = "6cf115d16b79ff296255dbec5bf97348ab746141"
PREVIOUS = Path(__file__).with_name("fe11_previous.jsonl")
# Digests of the original matrix inputs and the complete post-sync inventory.
TABLES = "5a54649896c5795269d2f8dff9dd2eee9953b10e4bbba80ea78e98b96bd557f3"
LEDGER = "cf90aa48c236ae3bafe936811f8884959c0a00b9272b136d55303fd7c7701525"
ARCHIVES = "7f28a69f877fc30577f94d38e0891ebdfe732a46342120f6660c440a981d6297"
FIRST_LIVE = "e08f8d80f5c6af4eeba63169bcb179ce0d722099ac9d6ff675a79412a5770ed6"
BASE_LIVE = "ac85573f11a21c6a360f3a7b9e691de5ddb8a20b5f451be98facfad60cfa5587"
LIVE = "6444cc408ac9c7651298f20c77272b370a444e17f448354412551788dcf4b7be"
FIRST_TABLES = "86727905a6a3212134413d5ad0457d9c30c8d7421b7e2b9b89dd045069662ae9"
LIVE_TABLES = "4b7eb9f6efa71b4ec59c8f3ff8c6c0525a0bcbcd6aebb9b2250fd68ffcf9f22e"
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


def inventory_names(book):
    for p in sorted(book.rglob("*")):
        require(not p.is_symlink(), f"Unexpected inventory symlink {p.name}")
        if not p.is_dir():
            require(p.is_file() and not p.stat().st_mode & 0o111, f"Invalid inventory mode {p.name}")
            yield p.relative_to(book).as_posix()


def inventory_digest(book):
    return digest((name, (book / name).read_bytes()) for name in inventory_names(book))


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


def previous_inputs(inputs, changes, expected, label):
    reverse = defaultdict(list)
    for change in changes:
        reverse[change["table"]].append(change)
    result = {name: restore(data, reverse.pop(name, ())) for name, data in inputs.items()}
    require(not reverse and digest(result.items()) == expected, f"{label} table content differs")
    return result


def first_inverse(inputs):
    """The seventh batch saved every changed field in the main-maintained log."""
    for name, count in (("definitions", 292), ("main-commits", 20), ("verification", 8)):
        yield {"table": f"changes/{name}.jsonl", "keep": count}
    records = inputs["changes/definitions.jsonl"].splitlines()[292:]
    require(len(records) == 18, "Expected 18 new definitions")
    for row in map(json.loads, records):
        key = row["id"]
        require(row["commit"] == PRODUCT and row.get("prior"), f"Missing prior values for {key}")
        group = "features" if key.startswith("F") else "interactions"
        # All 18 IDs still occupy their original ordinal. restore also checks the exact ID.
        yield {"table": f"{group}/{key[:3]}.jsonl", "line": int(key[4:]), "id": key, "previous": row["prior"]}


@cache
def live_tables(book):
    result = {name: (book / name).read_bytes() for name in names(book)}
    require(digest(result.items()) == LIVE_TABLES, "Current table content differs")
    return result


@cache
def first_tables(book):
    current = live_tables(book)
    return previous_inputs(current, first_inverse(current), FIRST_TABLES, "da458a80")


@cache
def tables(book):
    changes = map(json.loads, PREVIOUS.read_bytes().splitlines())
    return previous_inputs(first_tables(book), changes, TABLES, "FE0–10")


def progress_views(path):
    """Keep the original row intact, returning only the appended FE11 updates separately."""
    from fe12_progress import fe11_bytes

    frozen = []
    appended = {}
    checksum = sha256()
    with BytesIO(fe11_bytes(path)) as stream:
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


def inverse(book, before_commit=INVENTORY, after_commit=FIRST):
    """Generate previous fields exclusively from the two pinned Git revisions."""
    for name in names(book):
        old = revision(before_commit, name)
        new = revision(after_commit, name)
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


def check_tree(book, commit, inputs, expected):
    """Check every blob and file mode, including generated exports outside the input tables."""
    files = list(inventory_names(book))
    listing = subprocess.check_output(
        ["git", "ls-tree", "-rz", "--full-tree", f"{commit}:docs/product-inventory"]
    )
    paths = set()
    for entry in listing.rstrip(b"\0").split(b"\0"):
        metadata, name = entry.decode().split("\t", 1)
        require(metadata.startswith("100644 blob "), f"Unexpected mode at {commit} {name}")
        paths.add(name)
    require(set(files) == paths, f"Inventory files differ at {commit}")

    def contents():
        for name in files:
            data = revision(commit, name)
            if name in inputs:
                require(data == inputs[name], f"Wrong table at {commit} {name}")
            yield name, data

    require(digest(contents()) == expected, f"Inventory tree differs at {commit}")


def check_sources(book):
    """All seven product batches must account for every file and every changed ID."""
    commits = list(map(json.loads, live_tables(book)["changes/main-commits.jsonl"].splitlines()[14:]))
    sources = defaultdict(list)
    for row in map(json.loads, (book / "sources/delta.jsonl").read_bytes().splitlines()[37:]):
        sources[row["commit"]].append(row)
    for batch in commits:
        commit = batch["commit"]
        changes = subprocess.check_output(["git", "diff", "--name-only", "-z", f"{commit}^", commit])
        files = changes.decode().rstrip("\0").split("\0")
        records = sources.pop(commit, [])
        require(files == batch["files"] == [r["file"] for r in records], f"Wrong product files {commit}")
        require(
            {key for r in records for key in r["refs"]} == set(batch["changes"]),
            f"Wrong source refs {commit}",
        )
        for row in records:
            path = row["file"]
            blob = tree(commit)[path]
            data = subprocess.check_output(["git", "cat-file", "blob", blob])
            require(
                row["blob"] == blob
                and len(data) == row["bytes"]
                and sha256(data).hexdigest() == row["sha256"],
                f"Wrong product source {commit} {path}",
            )
    require(not sources, "Unexpected product sources")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git", action="store_true", help="compare restored bytes with pinned Git objects")
    parser.add_argument("--inverse", action="store_true", help="print the FE0–10 inverse for review")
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
        check_tree(book, INVENTORY, inputs, BASE_LIVE)
        check_tree(book, FIRST, first_tables(book), FIRST_LIVE)
        check_tree(book, CURRENT, live_tables(book), LIVE)
        check_sources(book)
        require(
            list(first_inverse(live_tables(book))) == list(inverse(book, FIRST, CURRENT)),
            "Wrong da458a80 inverse",
        )
        require(json.loads(SITES.read_text()) == dict(original_sites()), "Stale FE0 assertion index")
        original = subprocess.check_output(["git", "show", BASE + ":docs/progress/frontend.jsonl"])
        require(original == b"".join(map(encoded, rows)), "Wrong historical ledger")
        require(PREVIOUS.read_bytes() == b"".join(map(encoded, inverse(book))), "Stale inverse")
    print(
        f"FE0–10, {FIRST[:8]}, {CURRENT[:8]}: {len(inputs)} tables each, {len(rows)} ledger entries. Git comparison: {args.git}"
    )


if __name__ == "__main__":
    main()
