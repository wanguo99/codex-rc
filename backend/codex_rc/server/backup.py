"""Private snapshots and isolated restore rehearsal. Live state is never overwritten."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from base64 import b64decode, b64encode
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, time, time_ns
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..platform import host, temporary_state_directory, write_new_private_file
from .config import state_directory, private_file, read_key, validate_private_dir
from .operation_recovery import mark_interrupted
from .registry import TargetRegistry
from .repository import APPLICATION_ID, BASE_SCHEMA_VERSION, SCHEMA_VERSION, StateRepository
from .vault import CredentialVault, read_vault_key


def _digest(path: Path) -> str:
    with host.open_private_read(path) as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def _write_private(dest: Path, value: bytes):
    with host.create_private_exclusive(dest) as target:
        target.write(value)
        target.flush()
        os.fsync(target.fileno())


def _copy_private(source: Path, dest: Path):
    with host.open_private_read(source) as src, host.create_private_exclusive(dest) as target:
        shutil.copyfileobj(src, target)
        target.flush()
        os.fsync(target.fileno())


def inspect_database(path: Path) -> tuple[int, bool]:
    path = path.absolute()
    private_file(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise ValueError("Not a Codex RC database.")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if not 1 <= version <= SCHEMA_VERSION:
            raise ValueError("Unsupported database schema.")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("Database integrity check failed.")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Database foreign key check failed.")
        if (
            version >= 16
            and db.execute("SELECT pending FROM vault_manifest WHERE id=1").fetchone()[0] is not None
        ):
            raise ValueError("Complete the pending vault key rotation before backup or restore.")
        has_vault = bool(
            db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vault_metadata'").fetchone()
            and db.execute("SELECT 1 FROM vault_metadata WHERE id=1").fetchone()
        )
        return version, has_vault


def verify_vault_key(database: Path, directory: Path):
    with closing(sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        row = db.execute("SELECT nonce,key_check FROM vault_metadata WHERE id=1").fetchone()
    if row is None:
        raise ValueError("Vault marker is missing.")
    try:
        if (
            AESGCM(read_vault_key(directory)).decrypt(row[0], row[1], b"codex-rc:vault-check")
            != b"codex-rc:vault-key:v1"
        ):
            raise ValueError()
    except (InvalidTag, TypeError, ValueError):
        raise ValueError("Vault key authentication failed.") from None


def _recovery_key(directory: Path, backups: Path) -> bytes:
    path = directory / "backup-key"
    if not path.exists():
        if (
            any((item / "manifest.json").exists() for item in backups.iterdir() if item.is_dir())
            and not path.exists()
        ):
            raise ValueError("Existing encrypted backup requires its original recovery key.")
        try:
            write_new_private_file(path, os.urandom(32))
        except FileExistsError:
            pass  # A concurrent backup published the complete key.
    return read_key(path)


def _aad(version: int, database_digest: str):
    return f"codex-rc:central-backup:v1:{version}:{database_digest}".encode()


@dataclass(frozen=True, repr=False)
class _VerifiedBackup:
    version: int
    digest: str
    keys: dict[str, bytes]
    recovery_key: bytes


def _unpack(directory: Path, recovery_key: Path) -> _VerifiedBackup:
    directory = directory.absolute()
    validate_private_dir(directory)
    manifest_path = directory / "manifest.json"
    with host.open_private_read(manifest_path) as stream:
        manifest_data = stream.read(65537)
    if len(manifest_data) > 65536:
        raise ValueError("Invalid backup manifest.")
    manifest = json.loads(manifest_data)
    if not isinstance(manifest, dict):
        raise ValueError("Invalid backup manifest.")
    files = manifest.get("files", {})
    if (
        not isinstance(files, dict)
        or set(files) != {"central.sqlite3", "key-envelope"}
        or manifest.get("format") != 1
    ):
        raise ValueError("Invalid backup manifest.")
    for name, digest in files.items():
        if _digest(directory / name) != digest:
            raise ValueError("Backup checksum mismatch.")
    original_version, has_vault = inspect_database(directory / "central.sqlite3")
    if original_version != manifest.get("schema"):
        raise ValueError("Backup schema mismatch.")
    envelope = directory / "key-envelope"
    with host.open_private_read(envelope) as stream:
        value = stream.read(4097)
    if len(value) > 4096:
        raise ValueError("Invalid recovery envelope.")
    try:
        secret = read_key(recovery_key)
        keys = json.loads(
            AESGCM(secret).decrypt(value[:12], value[12:], _aad(original_version, files["central.sqlite3"]))
        )
        required = {"session-key"}
        if not isinstance(keys, dict) or set(keys) not in (required, required | {"vault-key"}):
            raise ValueError()
        if has_vault and "vault-key" not in keys:
            raise ValueError()
        decoded = {name: b64decode(key, validate=True) for name, key in keys.items()}
        if any(len(key) != 32 for key in decoded.values()):
            raise ValueError()
    except (InvalidTag, ValueError, TypeError, OSError):
        raise ValueError("Backup recovery key or envelope is invalid.") from None
    return _VerifiedBackup(original_version, files["central.sqlite3"], decoded, secret)


def _restore_private(directory, root, backup):
    _copy_private(directory / "central.sqlite3", root / "central.sqlite3")
    # Check the actual staged bytes before opening the database for writing.
    if _digest(root / "central.sqlite3") != backup.digest:
        raise ValueError("Backup changed during staging.")
    keys = backup.keys
    for name, key in keys.items():
        _write_private(root / name, key)
    read_key(root / "session-key")
    repo = StateRepository(root / "central.sqlite3")
    from .session_keys import active as active_session_key

    with repo.db() as db:
        active_session_key(db, keys["session-key"])
    if "vault-key" in keys:
        CredentialVault(TargetRegistry(repo), read_vault_key(root))
    version, _ = inspect_database(root / "central.sqlite3")
    if version != max(BASE_SCHEMA_VERSION, backup.version) or not repo.has_admin():
        raise ValueError("Backup cannot restore a usable administrator database.")
    return repo


def verify_backup(directory: Path, recovery_key: Path | None = None) -> int:
    """Rehearse restoring into a fresh private directory, never live state."""
    recovery_key = recovery_key or state_directory() / "backup-key"
    backup = _unpack(directory, recovery_key)
    with temporary_state_directory("codex-rc-restore-check-") as state:
        _restore_private(directory, state, backup)
    return backup.version


def stage_restore(
    directory: Path, destination: Path, recovery_key: Path | None = None, *, upgrade_schema: bool = False
):
    """Create a non-activated recovery directory; never replace an existing directory."""
    recovery_key = recovery_key or state_directory() / "backup-key"
    destination = destination.absolute()
    if destination.resolve() == state_directory().resolve():
        raise ValueError("Recovery destination must be separate from active configuration.")
    if destination.exists():
        raise FileExistsError(str(destination))
    backup = _unpack(directory, recovery_key)
    if upgrade_schema and backup.version < BASE_SCHEMA_VERSION:
        raise ValueError("Offline upgrade requires a backup with a revocation ledger.")
    staged = destination.with_name(f".restore-{uuid4().hex}")
    host.ensure_private_directory(staged)
    try:
        repo = _restore_private(directory, staged, backup)
        # Old browser sessions/notifications and unconfirmed mutations must
        # never become valid again after a recovery. Native sessions aren't touched.
        with repo.db(write=True) as db:
            if upgrade_schema:
                repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
                if backup.version < SCHEMA_VERSION:
                    from .device_recovery import stage_import_checks

                    stage_import_checks(db)
            db.execute("UPDATE devices SET revoked_at=? WHERE revoked_at IS NULL", (time(),))
            db.execute("DELETE FROM web_sessions")
            db.execute("DELETE FROM candidate_credentials")
            db.execute("DELETE FROM account_tickets")
            repo.clear_recovery(db)
            from ..recovery import quarantine

            quarantine(db, str(uuid4()))
            if backup.version < 22:
                # Older ledgers predate batches and the per-action recovery rules.
                db.execute(
                    """UPDATE central_operations SET state='unknown',updated_at=?
                       WHERE state IN ('submitting','awaiting_confirmation')""",
                    (time(),),
                )
            else:
                mark_interrupted(db, time())
        _write_private(staged / "backup-key", backup.recovery_key)
        version, has_vault = inspect_database(staged / "central.sqlite3")
        expected = SCHEMA_VERSION if upgrade_schema else max(BASE_SCHEMA_VERSION, backup.version)
        if version != expected or not repo.has_admin():
            raise ValueError("Staged database failed validation.")
        if has_vault:
            verify_vault_key(staged / "central.sqlite3", staged)
        host.publish_private_directory(staged, destination)
    finally:
        if staged.exists():
            shutil.rmtree(staged)


def snapshot_database(source: Path, dest: Path):
    """Take an exclusive private SQLite snapshot including committed WAL data."""
    private_file(source)
    with host.create_private_exclusive(dest):
        pass
    deadline = monotonic() + 60

    def progress(status, remaining, total):
        if monotonic() > deadline:
            raise TimeoutError("Codex RC snapshot exceeded its time budget.")

    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5)) as src:
        with closing(sqlite3.connect(dest)) as target:
            src.backup(target, pages=128, sleep=0.05, progress=progress)


def backup_state(directory: Path | None = None) -> Path:
    directory = (directory or state_directory()).absolute()
    validate_private_dir(directory)
    source = directory / "central.sqlite3"
    private_file(source)
    keys = {"session-key": read_key(directory / "session-key")}
    if (directory / "vault-key").exists():
        keys["vault-key"] = read_vault_key(directory)
    backups = directory / "backups"
    host.ensure_private_directory(backups, exist_ok=True)
    recovery_key = _recovery_key(directory, backups)
    stamp = str(time_ns())
    stage = backups / f".snapshot-{uuid4().hex}"
    host.ensure_private_directory(stage)
    try:
        dest = stage / "central.sqlite3"
        snapshot_database(source, dest)
        version, has_vault = inspect_database(dest)
        if has_vault and "vault-key" not in keys:
            raise ValueError("Vault key is required to back up this database.")
        database_digest = _digest(dest)
        nonce = os.urandom(12)
        payload = json.dumps({name: b64encode(key).decode() for name, key in keys.items()}).encode()
        _write_private(
            stage / "key-envelope",
            nonce + AESGCM(recovery_key).encrypt(nonce, payload, _aad(version, database_digest)),
        )
        manifest = {
            "format": 1,
            "schema": version,
            "files": {"central.sqlite3": database_digest, "key-envelope": _digest(stage / "key-envelope")},
        }
        _write_private(stage / "manifest.json", json.dumps(manifest).encode())
        verify_backup(stage, directory / "backup-key")
        if any(read_key(directory / name) != value for name, value in keys.items()):
            raise ValueError("Keys changed during backup; retry after key maintenance.")
        final = backups / ("central-" + stamp)
        host.publish_private_directory(stage, final)
        return final
    finally:
        if stage.exists():
            shutil.rmtree(stage)
