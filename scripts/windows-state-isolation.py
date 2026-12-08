"""Verify ordinary-account access to synthetic Windows state in the CI fixture."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from time import monotonic, sleep

from codex_rc.platform import host


FILES = (
    "central.sqlite3",
    "central.sqlite3-wal",
    "central.sqlite3-shm",
    "session-key",
    "vault-key",
    "tls.key",
    "backups/fixture",
    "staging/fixture",
)


def projection(root):
    host.require_unprivileged()
    host.ensure_private_directory(root, parents=True)
    for leaf in ("backups", "staging"):
        host.ensure_private_directory(root / leaf)
    for name in FILES[3:]:
        with host.create_private_exclusive(root / name) as file:
            file.write(b"synthetic fixture only")
    database = root / "central.sqlite3"
    with host.create_private_exclusive(database):
        pass
    return database


def hold(owner_path, finish: Path):
    database = projection(owner_path)
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        connection.execute("CREATE TABLE fixture(value INTEGER)")
        connection.execute("INSERT INTO fixture VALUES (1)")
        connection.commit()
        for name in FILES:
            host.private_file(owner_path / name)
        print(owner_path, flush=True)
        deadline = monotonic() + 90
        while not finish.is_file() and monotonic() < deadline:
            sleep(0.15)
        if not finish.is_file():
            raise TimeoutError("The second ordinary account did not finish its state access checks.")
        assert connection.execute("SELECT value FROM fixture").fetchone() == (1,)


def verify_other(owner_path, own_path):
    host.require_unprivileged()
    host.ensure_private_directory(own_path, parents=True)
    candidate = own_path / "fixture"
    with host.create_private_exclusive(candidate) as file:
        file.write(b"synthetic replacement")

    def open_read(path):
        os.close(os.open(path, os.O_RDONLY))

    def open_write(path):
        os.close(os.open(path, os.O_WRONLY))

    def replace(path):
        os.replace(candidate, path)

    for name in FILES:
        path = owner_path / name
        for attempt in (open_read, open_write, Path.unlink, replace):
            try:
                attempt(path)
            except PermissionError:
                continue
            raise AssertionError(f"Ordinary account obtained {attempt.__name__} access to synthetic {name}")
    print(f"PASS two independent ordinary accounts: {4 * len(FILES)} filesystem access denials", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("hold", "verify"))
    parser.add_argument("fixture")
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    root = host.default_state_directory().parent.parent / args.fixture
    if args.action == "hold":
        hold(root, args.path)
    else:
        verify_other(args.path, root)


if __name__ == "__main__":
    main()
