"""Check static ownership in the draft or published inventory, ignoring runtime verdicts."""

import argparse
from collections import Counter
import os
from pathlib import Path

from book import prepared, reachable, records
from contracts import mappings, read, require
from inventory import node
from ledger import dumps, inspect, partition, replay
from linkage import detailed_links
from menu import page as menu_page
from report import execute, verify_replay
import revision
from snapshot import BOOK, check_area


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--replay", action="store_true", help="Verify physical removals on a new copy")
    options.add_argument(
        "--capture", action="store_true", help="Replace published pages after all tests pass"
    )
    args = parser.parse_args()
    lab = check_area(args.lab)
    require(not (lab / "observation-only").exists(), "Use the unmarked snapshot")
    draft = BOOK / "pending.jsonl"
    if not args.capture and not draft.exists() and not draft.is_symlink():
        draft = BOOK / "entries.jsonl"
    require(draft.is_file() and not draft.is_symlink(), f"Missing or linked {draft.name}")
    print(f"Static input: {draft.name}", flush=True)
    node(lab, "scan")
    if args.capture:
        node(lab, "evidence")
        execute("capture", lab, draft=draft)
        return
    original = lab / "original"
    scan = read(lab / "scan.json")
    reachable(scan)
    catalog = scan["catalog"]
    links = mappings(original, catalog)
    entries = prepared(original, scan, records(draft), links)
    rows, gaps = partition(original, scan, entries, links)
    require(not gaps, "Unassigned sites")
    blocks = inspect(rows, original)
    api = [dict(id=key, **value) for key, value in detailed_links(original, catalog, links).items()]
    changes = revision.compare(entries, api)
    files = revision.compare_lines(rows, api)
    revision.page(entries, changes, files)
    menu_page(entries)
    print(
        dumps(
            dict(
                entries=len(entries),
                files=len(blocks),
                changes=Counter(r["kind"] for r in changes),
                hunks=sum(len(f["hunks"]) for f in files),
                sections=Counter(r["record"] for r in rows),
            )
        )
    )
    if args.replay:
        result = replay(lab, rows, fresh=True)
        verify_replay(lab, result, blocks)
        print(dumps(result))
    print("Static checks only. No test verdicts assigned.")


if __name__ == "__main__":
    main()
