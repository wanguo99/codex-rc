#!/usr/bin/env python3
"""Read-only inventory of reproducible dependencies in historical development builds."""

import argparse
import json
import os
import re
from pathlib import Path

BUILD_NAME = re.compile(r".+-build\.[A-Za-z0-9]{6}\Z")


def directory_size(path: Path) -> int:
    """Count regular file bytes without following links or crossing mount points."""
    device = path.stat().st_dev
    total = 0
    pending = [path]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if info.st_dev != device:
                    continue
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    total += info.st_size
    return total


def inventory(root: Path) -> dict:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Inventory root must be a real directory")
    candidates = []
    protected = 0
    for child in sorted(root.iterdir()):
        frontend = child / "frontend"
        dependencies = frontend / "node_modules"
        if (
            not BUILD_NAME.fullmatch(child.name)
            or child.is_symlink()
            or not child.is_dir()
            or frontend.is_symlink()
            or not frontend.is_dir()
            or dependencies.is_symlink()
            or not dependencies.is_dir()
            or dependencies.stat().st_dev != root.stat().st_dev
        ):
            protected += 1
            continue
        candidates.append(
            {"path": str(dependencies.relative_to(root)), "bytes": directory_size(dependencies)}
        )
    return {
        "readOnly": True,
        "candidates": candidates,
        "candidateBytes": sum(item["bytes"] for item in candidates),
        "protectedEntries": protected,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".local"))
    args = parser.parse_args()
    try:
        print(json.dumps(inventory(args.root), indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Inventory failed: {exc}\n")


if __name__ == "__main__":
    main()
