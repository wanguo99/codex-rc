"""F24-046/049/051. Restore private synthetic snapshots without starting RC."""

import argparse
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
from unittest.mock import patch

from codex_rc.recovery import inspect_restore, require_released
from codex_rc.server.backup import backup_state, inspect_database, verify_backup, verify_vault_key
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.repository import BASE_SCHEMA_VERSION, SCHEMA_VERSION, StateRepository
from test_rust_admin_cli import INIT, USER, invoke
from test_rust_backup_keys import COMPANION, DB, PERSONAL, RECOVERY
from test_rust_key_status import check, command, isolated
from test_rust_online_backup import MARKER, backup, inventory
from test_rust_prepare_upgrade import fixture


def stage(binary, archive, target=None, *extra, ok=True):
    arguments = ["stage-restore", "--backup-dir", archive]
    if target is not None:
        arguments.extend(["--restore-dir", target])
    arguments.extend(extra)
    before = inventory(archive)
    scratch = Path(os.environ["TMPDIR"])
    scratch_before = set(scratch.iterdir())
    result = command(binary, *arguments, ok=ok)
    check(inventory(archive) == before, "archive changed")
    check(set(scratch.iterdir()) == scratch_before, "rehearsal not discarded")
    return result


def inspect(binary, directory, *, ok=True):
    return command(binary, "inspect-restore", "--restore-dir", directory, ok=ok)


def check_target(binary, target, version, *, native=False):
    check(target.stat().st_mode & 0o777 == 0o700, "public recovery directory")
    files = {DB, "session-key", RECOVERY}
    if native:
        files.update((PERSONAL, MARKER))
    if (target / "vault-key").exists():
        files.add("vault-key")
        verify_vault_key(target / DB, target)
    check({p.name for p in target.iterdir()} == files, "unexpected recovery contents")
    for path in target.iterdir():
        check(path.stat().st_mode & 0o777 == 0o600, "public recovery file")
        check(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1, "linked file")
    before = inventory(target)
    status = inspect(binary, target)
    check(status == inspect_restore(target) == {"authorization": "isolated"}, "checkpoint mismatch")
    check(inspect_database(target / DB)[0] == version, "wrong recovery schema")
    try:
        require_released(target / DB)
    except ValueError as exc:
        check("isolated" in str(exc), "malformed checkpoint")
    else:
        raise AssertionError("recovered state is active")
    check(inventory(target) == before, "inspection modified private state")


def pre_ledger(source, version):
    initialize_private_directory(source)
    path = source / DB
    path.touch(mode=0o600)
    with closing(sqlite3.connect(path)) as db:
        StateRepository.upgrade(db, version, allow_upgrade=True)
        db.executescript(
            """INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at)
               VALUES ('owner','private-fixture','fixture','admin',1,1);
               INSERT INTO workspaces VALUES ('workspace','owner','fixture');
               INSERT INTO memberships VALUES ('workspace','owner','owner');"""
        )


def legacy_cases(binary, root):
    for version in (1, 17, 18, 19, 20, 21, 22, 23, 24, 25):
        source = root / f"legacy-{version}"
        if version < BASE_SCHEMA_VERSION:
            pre_ledger(source, version)
        else:
            fixture(source, version)
        original = (source / DB).read_bytes()
        archive = backup_state(source)
        target = root / f"restored-{version}"
        upgraded = root / f"upgraded-{version}"
        # Version 25 without the Rust companion requires explicit central-only selection.
        select = ["--python-backup"] if version == SCHEMA_VERSION else []
        if select:
            stage(binary, archive, target, ok=False)
        report = stage(binary, archive, None, *select, "--dry-run")
        check(report["dryRun"] and report["sourceSchema"] == version, "plain rehearsal")
        report = stage(binary, archive, target, *select)
        check(report["authorization"] == "isolated" and not report["personalCopied"], "legacy report")
        check_target(binary, target, max(BASE_SCHEMA_VERSION, version))
        check(verify_backup(archive, target / RECOVERY) == version, "unusable restored key")
        allowed = version >= BASE_SCHEMA_VERSION
        stage(binary, archive, upgraded, *select, "--upgrade-schema", "--dry-run", ok=allowed)
        check(not upgraded.exists(), "dry-run published a directory")
        report = stage(binary, archive, upgraded, *select, "--upgrade", ok=allowed)
        if allowed:
            check(report["sourceSchema"] == version and report["schema"] == SCHEMA_VERSION, "version")
            check_target(binary, upgraded, SCHEMA_VERSION)
        else:
            check(not upgraded.exists(), "upgrade without revocation ledger")
        check((source / DB).read_bytes() == original, "original was migrated")


def native_case(binary, root):
    state = root / "native"
    invoke(binary, [INIT, "--data-dir", state], prompts=[(USER, "fixture")], policy="random", ok=True)
    with closing(sqlite3.connect(state / PERSONAL)) as db:
        db.execute("INSERT INTO reading VALUES('t','s','thread',0,17,NULL)")
        db.commit()
    original = (state / DB).read_bytes()
    archive = backup(binary, state)
    target = root / "native-stage"
    stage(binary, archive, target, "--dry-run")
    check(not target.exists(), "native rehearsal published")
    report = stage(binary, archive, target)
    check(report["restoreVerified"] and report["personalCopied"], "native report")
    check_target(binary, target, SCHEMA_VERSION, native=True)
    for name in (MARKER, "session-key", "vault-key", RECOVERY):
        check((state / name).read_bytes() == (target / name).read_bytes(), "key or marker changed")
    with closing(sqlite3.connect((target / PERSONAL).as_uri() + "?mode=ro", uri=True)) as db:
        check(db.execute("SELECT revision FROM reading").fetchall() == [(17,)], "preferences lost")
    before = inventory(target)
    stage(binary, archive, target, ok=False)
    check(inventory(target) == before, "existing destination changed")
    check(original == (state / DB).read_bytes(), "live database changed")
    relocated = root / "relocated"
    shutil.copytree(archive, relocated)
    another = root / "explicit"
    stage(binary, relocated, another, ok=False)
    stage(binary, relocated, another, "--recovery-key", state / RECOVERY, "--upgrade")
    check_target(binary, another, SCHEMA_VERSION, native=True)
    (relocated / COMPANION).unlink()
    (relocated / PERSONAL).unlink()
    stage(binary, relocated, None, "--recovery-key", state / RECOVERY, "--dry-run", ok=False)


def invalid_paths(binary, root):
    source = root / "paths"
    fixture(source, 21)
    archive = backup_state(source)
    command(binary, "stage-restore", "--backup-dir", archive, ok=False)
    command(binary, "stage-restore", "--dry-run", ok=False)
    stage(binary, archive, source, ok=False)
    stage(binary, archive, archive / "nested", ok=False)
    blocked = root / "configured"
    with patch.dict(os.environ, CODEX_RC_CENTRAL_DIR=str(blocked)):
        stage(binary, archive, blocked, ok=False)
    check(not blocked.exists(), "published to configured state")
    link = root / "dangling"
    link.symlink_to(root / "not-created")
    stage(binary, archive, link, ok=False)
    check(link.is_symlink(), "replaced destination symlink")
    linked = root / "linked"
    linked.symlink_to(source, target_is_directory=True)
    stage(binary, archive, linked / "nested", ok=False)
    check(not (source / "nested").exists(), "followed a directory symlink")
    inspect(binary, source, ok=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with isolated() as root:
        legacy_cases(binary, root)
        native_case(binary, root)
        invalid_paths(binary, root)
    print("F24-046/049/051 private isolated restore checks passed")
