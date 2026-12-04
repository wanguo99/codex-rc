"""Offline, restartable re-encryption of the three SSH credential stores."""

import argparse
import json
import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile
from time import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..instance import instance_locks
from .config import private_file, read_key, validate_private_dir
from .repository import CentralRepository
from .vault import CredentialVault, VaultUnavailable, read_vault_key, versioned_aad

TABLES = ("target_credentials", "candidate_credentials", "target_passwords")
MARKER = b"codex-rc:vault-key:v1"
CHECK = b"codex-rc:vault-check"


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def staging_key(path):
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent) as tmp:
            tmp.write(secrets.token_bytes(32))
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, path)
        sync_directory(path.parent)
    return read_key(path)


def authenticates(key, nonce, check, context):
    try:
        return AESGCM(key).decrypt(nonce, check, context) == MARKER
    except (ValueError, TypeError, InvalidTag):
        return False


def remaining(db, version):
    return sum(
        db.execute(
            f"SELECT COUNT(*) FROM {table} WHERE ciphertext IS NOT NULL AND key_version=?", (version,)
        ).fetchone()[0]
        for table in TABLES
    )


def migrate_batch(db, source, destination, version, limit, deadline):
    for table in TABLES:
        rows = db.execute(
            f"SELECT * FROM {table} WHERE ciphertext IS NOT NULL AND key_version=? ORDER BY target_id LIMIT ?",
            (version, limit),
        ).fetchall()
        for row in rows:
            if time() >= deadline:
                raise VaultUnavailable("Old-key migration window expired.")
            target = row["target_id"]
            binding = db.execute("SELECT * FROM approved_bindings WHERE target_id=?", (target,)).fetchone()
            if binding is None:
                raise VaultUnavailable("Original credential binding unavailable.")
            context = (
                CredentialVault.password_aad(binding, target, row["revision"])
                if table == "target_passwords"
                else CredentialVault.aad(binding, target, row["revision"], row["public_key"])
            )
            try:
                plain = source.decrypt(row["nonce"], row["ciphertext"], versioned_aad(version, context))
            except (InvalidTag, ValueError, TypeError):
                raise VaultUnavailable("Credential authentication failed during rotation.") from None
            nonce = secrets.token_bytes(12)
            cipher = destination.encrypt(nonce, plain, versioned_aad(version + 1, context))
            db.execute(
                f"UPDATE {table} SET key_version=?,nonce=?,ciphertext=? WHERE target_id=? AND key_version=?",
                (version + 1, nonce, cipher, target, version),
            )
        limit -= len(rows)
        if not limit:
            return


def rotate_vault(database, expected, *, batch_size=100, one_batch=False, renew=False):
    if not 1 <= expected < 2**31 or not 1 <= batch_size <= 1000:
        raise ValueError("Invalid expected vault version or batch size.")
    directory = database.parent
    validate_private_dir(directory)
    private_file(database)
    next_version = expected + 1
    candidate = directory / f"vault-key.next-{next_version}"
    check_context = versioned_aad(next_version, b"vault-rotation-check")
    with instance_locks(database):
        repo = CentralRepository(database)
        current = read_vault_key(directory)
        with repo.db(write=True) as db:
            manifest = db.execute("SELECT * FROM vault_manifest WHERE id=1").fetchone()
            old = db.execute("SELECT nonce,key_check FROM vault_metadata WHERE id=1").fetchone()
            if old is None:
                raise VaultUnavailable("Initialize the credential vault before rotation.")
            current_is_old = authenticates(current, old["nonce"], old["key_check"], CHECK)
            if manifest["active"] == next_version and manifest["pending"] is None and current_is_old:
                return {"version": next_version, "remaining": 0, "complete": True}
            if manifest["active"] != expected or manifest["pending"] not in (None, next_version):
                raise VaultUnavailable("Vault manifest version changed.")
            if manifest["pending"] is None:
                if not current_is_old:
                    raise VaultUnavailable("Original vault key failed authentication.")
                key = staging_key(candidate)
                if key == current:
                    raise VaultUnavailable("Pending vault key must be distinct from the active key.")
                nonce = secrets.token_bytes(12)
                db.execute(
                    """UPDATE vault_manifest SET pending=?,decrypt_until=?,pending_nonce=?,pending_check=? WHERE id=1""",
                    (next_version, time() + 86400, nonce, AESGCM(key).encrypt(nonce, MARKER, check_context)),
                )
                repo.audit_event(db, None, "vault.rotate.begin", "success")
            elif renew:
                if not current_is_old:
                    raise VaultUnavailable("Cannot extend old-key access without the original key.")
                db.execute("UPDATE vault_manifest SET decrypt_until=? WHERE id=1", (time() + 86400,))
                repo.audit_event(db, None, "vault.rotate.extend", "success")
        with repo.db() as db:
            manifest = db.execute("SELECT * FROM vault_manifest WHERE id=1").fetchone()
        key = read_key(candidate) if candidate.exists() else current
        if not authenticates(key, manifest["pending_nonce"], manifest["pending_check"], check_context):
            raise VaultUnavailable("Pending vault key failed authentication.")
        # After the key file switch, recovery only needs to commit the new manifest.
        source = AESGCM(current)
        destination = AESGCM(key)
        while True:
            with repo.db(write=True) as db:
                count = remaining(db, expected)
                if count:
                    if time() >= manifest["decrypt_until"] or not current_is_old:
                        raise VaultUnavailable(
                            "Old-key migration window expired or original key unavailable."
                        )
                    migrate_batch(db, source, destination, expected, batch_size, manifest["decrypt_until"])
                    count = remaining(db, expected)
            # All ciphertext must be durable before the only active key file is switched.
            if count == 0:
                with repo.db(write=True) as db:
                    for table in TABLES:
                        if db.execute(
                            f"SELECT 1 FROM {table} WHERE ciphertext IS NOT NULL AND key_version!=? LIMIT 1",
                            (next_version,),
                        ).fetchone():
                            raise VaultUnavailable("Unexpected credential key version.")
                    if candidate.exists():
                        os.replace(candidate, directory / "vault-key")
                        sync_directory(directory)
                    nonce = secrets.token_bytes(12)
                    db.execute(
                        "UPDATE vault_metadata SET nonce=?,key_check=? WHERE id=1",
                        (nonce, destination.encrypt(nonce, MARKER, CHECK)),
                    )
                    db.execute(
                        """UPDATE vault_manifest SET active=?,pending=NULL,decrypt_until=NULL,
                                pending_nonce=NULL,pending_check=NULL WHERE id=1""",
                        (next_version,),
                    )
                    repo.audit_event(db, None, "vault.rotate.finish", "success")
            if count == 0 or one_batch:
                return {
                    "version": next_version if count == 0 else expected,
                    "remaining": count,
                    "complete": count == 0,
                }


def key_status_cli(argv):
    parser = argparse.ArgumentParser(prog="codex-rc key-status")
    parser.add_argument("--database", type=Path, required=True)
    path = parser.parse_args(argv).database.expanduser().absolute()
    validate_private_dir(path.parent)
    private_file(path)
    with CentralRepository.inspect(path) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] >= 16:
            row = db.execute("SELECT active,pending,decrypt_until FROM vault_manifest").fetchone()
            browser = db.execute("SELECT version FROM web_auth_key").fetchone()
            result = {
                "vaultVersion": row["active"],
                "pendingVersion": row["pending"],
                "decryptUntil": row["decrypt_until"],
                "remaining": remaining(db, row["active"]) if row["pending"] else 0,
                "webSessionVersion": browser[0] if browser else 1,
            }
        else:
            result = {
                "vaultVersion": 1,
                "pendingVersion": None,
                "decryptUntil": None,
                "remaining": 0,
                "webSessionVersion": 1,
            }
    print(json.dumps(result))
    return 0


def rotation_cli(argv):
    parser = argparse.ArgumentParser(prog="codex-rc rotate-vault")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--from-version", type=int, required=True)
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--one-batch", action="store_true")
    parser.add_argument("--renew-window", action="store_true")
    args = parser.parse_args(argv)
    print(
        json.dumps(
            rotate_vault(
                args.database.expanduser().absolute(),
                args.from_version,
                batch_size=args.batch_size,
                one_batch=args.one_batch,
                renew=args.renew_window,
            )
        )
    )
    return 0
