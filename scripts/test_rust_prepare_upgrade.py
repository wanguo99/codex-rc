"""F24-142. Prepare only disposable, stopped Python installations for review."""

import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
from time import time
from unittest.mock import patch

from codex_rc.instance import instance_locks
from codex_rc.recovery import inspect_restore, quarantine, reconcile, require_released
from codex_rc.server.backup import inspect_database, verify_backup, verify_vault_key
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.personal import personal_db
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.session_keys import rotate
from codex_rc.server.vault import CredentialVault, initialize_vault_key
from test_rust_backup_keys import DB, ENVELOPE, MANIFEST, PERSONAL, RECOVERY
from test_rust_key_status import check, command, isolated


def fixture(source, version):
    initialize_private_directory(source)
    database = source / DB
    repo = StateRepository(database)
    admin = repo.bootstrap_admin("private-fixture", "synthetic-hash")
    with repo.db(write=True) as db:
        repo.upgrade(db, version, allow_upgrade=True)
    if version in (23, 24):
        registry = TargetRegistry(repo)
        key = initialize_vault_key(registry, source)
        if version == 23:
            CredentialVault(registry, key)
            rotate(database, 1)
    repo.add_placeholder(admin["id"], "Fixture", "ssh")
    repo.issue(admin["id"], "synthetic-hash", "synthetic-device", time() + 900)
    return repo


def prepare(binary, source, destination, *, ok=True):
    return command(binary, "prepare-upgrade", "--data-dir", source, "--restore-dir", destination, ok=ok)


def cli_errors(binary, root):
    source, destination = root / "parser", root / "no-destination"
    fixture(source, 24)
    paths = ["--data-dir", source, "--restore-dir", destination]
    for args, status in (
        (paths[:2], 2),
        (paths[2:], 2),
        (["--data-d", *paths[1:]], 2),
        ([*paths, "--apply"], 2),
        ([*paths[:3], source], 1),
    ):
        result = subprocess.run(
            [binary, "prepare-upgrade", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            umask=0o077,
            timeout=20,
        )
        check(result.returncode == status and not result.stdout and result.stderr, "CLI error contract")
    prepare(binary, Path("relative"), destination, ok=False)
    check(not destination.exists() and not (source / "backups").exists(), "parser created state")


def validate(source, destination, version, report):
    original = source / DB
    staged = destination / DB
    check(inspect_database(original)[0] == version, "source schema changed")
    check(inspect_restore(destination) == {"authorization": "isolated"}, "unexpected activation")
    try:
        require_released(staged)
    except ValueError as error:
        check("isolated" in str(error), "invalid checkpoint")
    else:
        raise AssertionError("service start permitted")
    with StateRepository.inspect(staged) as db:
        columns = [row["name"] for row in db.execute("PRAGMA table_info(restore_checkpoint)")]
        check(columns == ["id", "checkpoint", "state"], "legacy checkpoint layout")
        check(not db.execute("SELECT 1 FROM devices WHERE revoked_at IS NULL").fetchall(), "live device")
        check(not db.execute("SELECT 1 FROM web_sessions").fetchall(), "live browser session")
        check(db.execute("SELECT count(*) FROM target_grants").fetchone()[0] == 1, "grant lost")
    name = report["backup"]
    check(name.startswith("central-") and name[8:].isdigit(), "backup name")
    archive = source / "backups" / name
    check({p.name for p in archive.iterdir()} == {DB, MANIFEST, ENVELOPE}, "format 1 inventory")
    check(verify_backup(archive, source / RECOVERY) == version, "rollback rehearsal")
    expected = reconcile(destination, original, apply=False)
    personal = (source / PERSONAL).exists()
    expected.update(schema=SCHEMA_VERSION, sourceSchema=version, personalCopied=personal, backup=name)
    check(report == expected, "Python reconciliation preview differs")
    check(not report["conflicts"] and not any(report["changes"].values()), "authorization changed")
    vault = (source / "vault-key").exists()
    check(inspect_database(staged) == (SCHEMA_VERSION, vault), "staged schema or vault")
    files = {DB, "session-key", RECOVERY}
    if vault:
        files.add("vault-key")
        verify_vault_key(staged, destination)
    if personal:
        files.add(PERSONAL)
        uri = (destination / PERSONAL).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            check(db.execute("SELECT data FROM appearance").fetchall() == [("{}",)], "WAL data lost")
    check({p.name for p in destination.iterdir()} == files, "unexpected staged files")
    for directory in (destination, archive):
        check(directory.stat().st_mode & 0o777 == 0o700, "private directory")
        for path in directory.iterdir():
            check(path.stat().st_mode & 0o777 == 0o600 and path.stat().st_nlink == 1, "private file")
    for name in files - {DB, PERSONAL}:
        check((destination / name).read_bytes() == (source / name).read_bytes(), "key mismatch")


def supported(binary, root):
    for version in range(21, 25):
        source, destination = root / f"before-{version}", root / f"after-{version}"
        repo = fixture(source, version)
        database = source / DB
        before = database.read_bytes()
        if version == 24:
            with personal_db(database) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("INSERT INTO appearance VALUES ('fixture','example','{}')")
                db.commit()
                check((source / (PERSONAL + "-wal")).stat().st_size > 0, "missing WAL fixture")
                report = prepare(binary, source, destination)
        else:
            report = prepare(binary, source, destination)
        validate(source, destination, version, report)
        check(before == database.read_bytes(), "source image changed")
        check(repo.identity("synthetic-device") is not None, "source session lost")
        prepare(binary, source, destination, ok=False)
        check(len(list((source / "backups").iterdir())) == 1, "extra backup")


def refused(binary, root):
    source, destination = root / "blocked", root / "never-published"
    repo = fixture(source, 24)
    with instance_locks(source / DB):
        prepare(binary, source, destination, ok=False)
    for invalid in (source, source / "nested", Path("relative"), root / "missing" / "child"):
        prepare(binary, source, invalid, ok=False)
    with patch.dict(os.environ, CODEX_RC_CENTRAL_DIR=str(root / "other")):
        prepare(binary, source, destination, ok=False)
    destination.symlink_to(root / "missing")
    prepare(binary, source, destination, ok=False)
    check(destination.is_symlink(), "replaced dangling link")
    destination.unlink()
    with repo.db(write=True) as db:
        db.execute(
            """INSERT INTO central_operations
               (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                created_at,updated_at,account_scope,actor_device,origin_epoch)
               SELECT target_id,workspace_id,user_id,'operation','thread','settings','fixture','submitting',
                      1,2,'account','device','epoch' FROM target_grants"""
        )
    for state in ("submitting", "awaiting_confirmation"):
        with repo.db(write=True) as db:
            db.execute("UPDATE central_operations SET state=?", (state,))
        prepare(binary, source, destination, ok=False)
    with repo.db(write=True) as db:
        db.execute("UPDATE central_operations SET state='unknown'")
        quarantine(db, "previous")
    prepare(binary, source, destination, ok=False)
    check(not (source / "backups").exists(), "unsafe source reached backup")
    for version in (20, 25):
        unsupported = root / f"unsupported-{version}"
        fixture(unsupported, version)
        prepare(binary, unsupported, destination, ok=False)
        check(not (unsupported / "backups").exists(), "unsupported revision backed up")
    check(not destination.exists(), "unsafe upgrade published")


def cleanup(binary, root):
    source, destination = root / "cleanup", root / "unpublished"
    repo = fixture(source, 23)
    vault = source / "vault-key"
    saved = vault.read_bytes()
    vault.write_bytes(os.urandom(32))
    prepare(binary, source, destination, ok=False)
    vault.write_bytes(saved)
    check(not (source / "backups").exists(), "unverified vault backed up")
    unrelated = root / ".rc-upgrade-unrelated"
    unrelated.mkdir(mode=0o700)
    before = set(root.iterdir())
    personal = source / PERSONAL
    personal.symlink_to(source / DB)
    prepare(binary, source, destination, ok=False)
    check(personal.is_symlink() and set(root.iterdir()) == before, "failed personal cleanup")
    personal.unlink()
    user = repo.create_user("member", "fixture")
    repo.add_placeholder(user["id"], "Fixture", "ssh")
    with repo.db(write=True) as db:
        db.execute("UPDATE users SET enabled=0 WHERE id=?", (user["id"],))
    prepare(binary, source, destination, ok=False)
    check(set(root.iterdir()) == before, "authorization mismatch published")
    archives = set((source / "backups").iterdir())
    check(len(archives) == 2, "expected two rollback images")
    for archive in archives:
        check(verify_backup(archive, source / RECOVERY) == 23, "rollback image lost")
    (source / RECOVERY).unlink()
    prepare(binary, source, destination, ok=False)
    check(not (source / RECOVERY).exists(), "lost backup key replaced")
    check(set((source / "backups").iterdir()) == archives, "previous backups changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with isolated() as root:
        cli_errors(binary, root)
        supported(binary, root)
        refused(binary, root)
        cleanup(binary, root)
    print("F24-142 offline Python upgrade preparation checks passed")
