#!/usr/bin/env python3
"""Read-only inventory of historical build dependencies and release retention."""

import argparse
import json
import os
import re
import stat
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


RELEASE_NAME = re.compile(r"[0-9a-f]{12}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")


def real_directory(path: Path, device: int) -> bool:
    return not path.is_symlink() and path.is_dir() and path.stat().st_dev == device


def marker(path: Path, device: int) -> str:
    """Read only small, regular release metadata files, never a linked file."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_dev != device or info.st_size > 4096:
        raise ValueError("Invalid release marker")
    return path.read_text(encoding="ascii").strip()


def release_inventory(root: Path, keep: int = 2, protected_names: tuple[str, ...] = ()) -> dict:
    """Preview ordinary ready releases; never authorize or perform removal."""
    if root.is_symlink() or not root.is_dir() or keep < 0:
        raise ValueError("Invalid release root or retention count")
    root = root.resolve()
    device = root.stat().st_dev
    releases = root / "releases"
    if not real_directory(releases, device):
        raise ValueError("Expected a real releases directory")
    available = {}
    reasons = {}
    for child in sorted(releases.iterdir()):
        if not RELEASE_NAME.fullmatch(child.name) or not real_directory(child, device):
            reasons[child.name] = {"unknown-or-legacy"}
            continue
        try:
            commit = marker(child / ".ready", device)
            if not COMMIT.fullmatch(commit) or not commit.startswith(child.name):
                raise ValueError("Invalid ready marker")
            available[child.name] = (child / ".ready").stat().st_mtime_ns
        except (OSError, ValueError):
            reasons[child.name] = {"not-ready"}

    def protect(name: str, reason: str):
        if name not in available:
            raise ValueError("Unverified release reference")
        reasons.setdefault(name, set()).add(reason)

    def pointer(value: str) -> str:
        p = Path(value)
        if value == p.name:
            return value
        if p.parent == releases:
            return p.name
        raise ValueError("Release reference outside releases")

    # Missing, malformed or ambiguous rollback metadata prevents all candidacy.
    verified = True
    try:
        current = root / "current"
        if not current.is_symlink():
            raise ValueError("Missing current symlink")
        current_link = Path(os.readlink(current))
        if not current_link.is_absolute():
            current_link = root / current_link
        protect(pointer(str(current_link)), "current")
        previous = root / "previous"
        if previous.is_symlink():
            previous_link = Path(os.readlink(previous))
            if not previous_link.is_absolute():
                previous_link = root / previous_link
            protect(pointer(str(previous_link)), "previous")
        elif previous.exists():
            raise ValueError("Invalid previous reference")
        for name in protected_names:
            protect(name, "operator-protected")
        state = root / "state"
        checkpoints = state / "release-checkpoints"
        if not real_directory(state, device) or not real_directory(checkpoints, device):
            raise ValueError("Missing or unsafe checkpoint directory")
        for entry in checkpoints.iterdir():
            if not real_directory(entry, device):
                raise ValueError("Unknown checkpoint entry")
            if RELEASE_NAME.fullmatch(entry.name):
                protect(entry.name, "checkpoint")
            elif entry.name.startswith("pre-") and RELEASE_NAME.fullmatch(entry.name[4:]):
                protect(entry.name[4:], "checkpoint")
                protect(pointer(marker(entry / "previous-release", device)), "checkpoint")
                protect(pointer(marker(entry / "active-release", device)), "checkpoint")
            else:
                raise ValueError("Unknown checkpoint format")
    except (OSError, ValueError):
        verified = False

    ordinary = sorted(
        (name for name in available if name not in reasons),
        key=lambda name: (available[name], name),
        reverse=True,
    )
    for name in ordinary[:keep]:
        reasons.setdefault(name, set()).add("recent")
    if not verified:
        for name in available:
            reasons.setdefault(name, set()).add("unverified-retention-metadata")

    candidates = [
        {"path": str(Path("releases") / name), "bytes": directory_size(releases / name)}
        for name in ordinary[keep:]
        if name not in reasons
    ]
    return {
        "readOnly": True,
        "policy": "proposed-preview-only",
        "referencesVerified": verified,
        "keepOrdinary": keep,
        "candidates": candidates,
        "candidateBytes": sum(item["bytes"] for item in candidates),
        "protected": [{"name": name, "reasons": sorted(values)} for name, values in sorted(reasons.items())],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    roots = parser.add_mutually_exclusive_group()
    roots.add_argument("--root", type=Path, default=Path(".local"))
    roots.add_argument("--release-root", type=Path)
    parser.add_argument("--keep", type=int, default=2, help="Ordinary ready releases to retain in preview")
    parser.add_argument("--protect", action="append", default=[], help="Additional release name to protect")
    args = parser.parse_args()
    try:
        result = (
            release_inventory(args.release_root, args.keep, tuple(args.protect))
            if args.release_root is not None
            else inventory(args.root)
        )
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Inventory failed: {exc}\n")


if __name__ == "__main__":
    main()
