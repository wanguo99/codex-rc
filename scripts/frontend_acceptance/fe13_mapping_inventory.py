"""Present BUILD-16 changes alongside the immutable FE13.4 mapping."""

from collections import defaultdict
import json

from fe11_baseline import index, require
from fe13_inventory import (
    DEVTOOL,
    MATRIX,
    MATRIX_PRODUCT,
    ORIGIN,
    build16_definitions,
    inventory_commit,
    previous_tables,
)
from fe13_mapping_sources import excerpt
from matrix import BOOK


def records(pattern):
    """Keep FE13.4 pinned. Contract and review inputs outside the frozen tables are unchanged."""
    frozen = previous_tables(BOOK)
    for path in sorted(BOOK.glob(pattern)):
        key = path.relative_to(BOOK).as_posix()
        data = frozen[key] if key in frozen else path.read_bytes()
        yield from map(json.loads, data.splitlines())


def review(book):
    """Check changed references against their actual revisions without upgrading any verdict."""
    commit = inventory_commit(book)
    if commit == ORIGIN:
        return {"commit": commit}, {}

    def current(name):
        return list(map(json.loads, (book / name).read_bytes().splitlines()))

    old = previous_tables(book)
    definitions = build16_definitions((book / "changes/definitions.jsonl").read_bytes(), commit)
    updates = defaultdict(dict)
    edited = {r["id"] for r in definitions}
    changed_refs = 0
    for prefix in sorted({key[:3] for key in edited}):
        group = "features" if prefix.startswith("F") else "interactions"
        file = f"{group}/{prefix}.jsonl"
        before = index(map(json.loads, old[file].splitlines()))
        for item in current(file):
            key = item["id"]
            if key not in edited:
                continue
            updates[key]["product"] = item
            for field in ("frontend", "backend", "sources", "checks"):
                for ref in item.get(field, []):
                    if ref in before[key].get(field, []):
                        continue
                    require(excerpt(item["revision"], ref) == excerpt(commit, ref), f"Review {key} {ref}")
                    changed_refs += 1

    for name, field in (
        ("acceptance/feature.jsonl", "acceptance"),
        ("mappings/independent.jsonl", "independent"),
    ):
        for original, item in zip(map(json.loads, old[name].splitlines()), current(name), strict=True):
            if item != original:
                require(item["id"] in edited, f"Unexpected {field} change")
                updates[item["id"]][field] = item

    base = json.loads((book / "baseline.json").read_bytes())
    revisions = {base["revieweeeaea9b"]}
    if commit in (MATRIX, DEVTOOL):
        revisions.add(MATRIX_PRODUCT)
    moved = revised = 0
    for link in current("sources/relocations.jsonl"):
        if link.get("revision") not in revisions:
            continue
        source = excerpt(base[link["origin"]], link["source"])
        target = excerpt(link["revision"], link["current"])
        require(target == excerpt(commit, link["current"]), "Stale BUILD-16 location")
        require(link["kind"] == ("区间移动" if source == target else "改写区间"), "Unreviewed relocation")
        moved += source == target
        revised += source != target
        for key in link["items"]:
            updates[key].setdefault("relocations", []).append({k: v for k, v in link.items() if k != "items"})
    expected = (23, 305, 185, 4) if commit in (MATRIX, DEVTOOL) else (23, 301, 184, 4)
    require((len(edited), changed_refs, moved, revised) == expected, "Review BUILD-16 source coverage")
    return dict(
        commit=commit, edited=sorted(edited), changedReferences=changed_refs, moved=moved, revised=revised
    ), dict(updates)
