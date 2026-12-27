"""Prepare a stopped installation for explicit, reversible schema cutover."""

import argparse
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .config_file import configuration_environment
from .instance import instance_locks
from .platform import host
from .recovery import connect, reconcile, require_released
from .server.backup import backup_state, inspect_database, snapshot_database, stage_restore
from .server.config import state_directory
from .server.repository import SCHEMA_VERSION


def prepare_upgrade(destination: Path):
    """Only publish an isolated copy. Reconciliation must run again before activation."""
    host.require_unprivileged()
    source = state_directory()
    host.validate_private_dir(source)
    source = source.resolve(strict=True)
    if not destination.is_absolute() or destination.is_symlink() or destination.exists():
        raise ValueError("Use a new, absolute --restore-dir separate from the existing installation.")
    destination = destination.parent.resolve(strict=True) / destination.name
    if destination.is_relative_to(source):
        raise ValueError("The upgrade directory must be outside the source directory.")
    database = source / "central.sqlite3"
    personal = source / "central.sqlite3.personal.sqlite3"
    with instance_locks(database):
        previous, _ = inspect_database(database)
        if not 21 <= previous < SCHEMA_VERSION:
            raise ValueError("Expected an older schema (21–24). For the current schema use a normal update.")
        require_released(database)
        with closing(connect(database, "ro")) as db:
            if db.execute(
                "SELECT 1 FROM central_operations WHERE state IN ('submitting','awaiting_confirmation') LIMIT 1"
            ).fetchone():
                raise ValueError("Resolve pending operations in the previous installation before upgrading.")
        # backup_state also performs a full isolated restore check. Never modify the source database.
        snapshot = backup_state(source)
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".rc-upgrade-") as temp:
            staged = Path(temp) / "staged"
            stage_restore(snapshot, staged, upgrade_schema=True)
            has_personal = personal.exists() or personal.is_symlink()
            if has_personal:
                copy = staged / personal.name
                snapshot_database(personal, copy)
                with closing(sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)) as db:
                    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                        raise ValueError("Personal preferences database integrity check failed.")
            report = reconcile(staged, database, apply=False)
            if (
                report["authorization"] != "isolated"
                or report["conflicts"]
                or any(report["changes"].values())
            ):
                raise ValueError(
                    "Upgrade requires manual review. No copy was published. "
                    f"Conflicts: {report['conflicts']}, authorization changes: {report['changes']}."
                )
            host.publish_private_directory(staged, destination)
        return report | {
            "sourceSchema": previous,
            "schema": SCHEMA_VERSION,
            "backup": snapshot.name,
            "personalCopied": has_personal,
        }


def prepare_cli(argv):
    parser = argparse.ArgumentParser(
        prog="codex-rc prepare-upgrade",
        allow_abbrev=False,
        description="Stop RC first. Back up and check a separate, isolated copy. TLS and service configuration stay in place.",
        epilog="After review, use reconcile-restore with the same directories and --apply before switching.",
    )
    parser.add_argument(
        "--data-dir", type=Path, required=True, help="Absolute path to the old private state."
    )
    parser.add_argument(
        "--restore-dir", type=Path, required=True, help="New private directory, must not exist."
    )
    args = parser.parse_args(argv)
    if not args.data_dir.is_absolute():
        parser.error("Use an absolute --data-dir.")
    with configuration_environment(None, data_dir=args.data_dir):
        print(json.dumps(prepare_upgrade(args.restore_dir), separators=(",", ":")))
    return 0
