"""Upgrade a disposable P4 installation and roll back from its untouched snapshot."""

import argparse
from contextlib import closing
from pathlib import Path
from shutil import copytree
import sqlite3
import stat
import tempfile

from rust_cli import free_port, start
from rust_diff import check, db_snapshot, private_environment
from test_rust_installed import DB, MATERIAL, entries, first_run, inspect, rejected, restart, snapshot


def version(directory):
    personal = directory / (DB + ".personal.sqlite3")
    check(stat.S_IMODE(personal.stat().st_mode) == 0o600, "private personal DB")
    with closing(sqlite3.connect(personal.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "integrity")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "references")
        return db.execute("PRAGMA user_version").fetchone()[0]


def rollback_indexes(dist: Path, previous_dist: Path | None = None) -> tuple[bytes, bytes]:
    """Pin both expected pages before startup. Omission requires identical Web builds."""

    def read_index(folder):
        page = folder / "index.html"
        check(page.is_file() and not page.is_symlink(), "expected a regular dist/index.html")
        data = page.read_bytes()
        check(bool(data), "empty dist/index.html")
        return data

    current = read_index(dist)
    previous = current if previous_dist is None else read_index(previous_dist)
    return previous, current


def exercise(previous, binary, dist, root, previous_dist=None):
    old_index, current_index = rollback_indexes(dist, previous_dist)
    port = free_port()
    check(port not in (7002, 8001), "reserved")
    old, profile = first_run(previous, root, port)
    with start(previous, profile) as initial:
        check(bool(initial), "initial P4 administrator")
        entries(old, port, old_index)
    baseline = db_snapshot(old / DB)
    check(version(old) == 3, "P4 personal schema")
    archived = snapshot(old)
    upgraded = copytree(old, root / "upgrade")
    inspect(binary, upgraded)
    check(version(upgraded) == 3, "read-only check mutated P4")
    restart(binary, upgraded, port, current_index)
    check(version(upgraded) == 8, "P5 personal schema")
    inspect(binary, upgraded)
    current = snapshot(upgraded)
    rejected(previous, "--check", "--data-dir", upgraded, label="P4 must refuse P5")
    check(snapshot(upgraded) == current, "downgrade probe touched the new state")
    restored = copytree(old, root / "restore")
    restart(previous, restored, port, old_index)
    check(version(restored) == 3, "restored P4 personal schema")
    for directory in (restored, upgraded):
        check(db_snapshot(directory / DB) == baseline, "central state changed")
        files = snapshot(directory)
        for name in MATERIAL:
            check(files[name][-1] == archived[name][-1], "installation identity changed")
            check(files[name][0] & 0o077 == 0 and files[name][1] != archived[name][1], "private copy")
    check(snapshot(old) == archived and snapshot(upgraded) == current, "offline copy not preserved")
    print(
        "PASS P4 v3 -> P5 v8, reject downgrade, restore v3. Same central state and identity, matching HTTPS pages."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument(
        "--previous-dist", type=Path, help="old Web dist, defaults to --dist for identical builds"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work, private_environment(Path(work)):
        exercise(
            args.previous.resolve(strict=True),
            args.binary.resolve(strict=True),
            args.dist.resolve(strict=True),
            Path(work),
            args.previous_dist,
        )
