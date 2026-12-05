"""Authenticated archives of a single consistency point across a combined RC deployment."""

from contextlib import ExitStack, closing
import ctypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import tarfile
from uuid import uuid4
from .recovery import quarantine
from tempfile import TemporaryDirectory
from time import monotonic, time, time_ns

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .auth import Auth
from .central.backup import _copy_private, _fsync_dir, _write_private, inspect_database, verify_vault_key
from .central.config import private_file, read_key, validate_private_dir
from .central.repository import CentralRepository
from .central.session_keys import active as session_key
from .local_account import read_local_account
from .local_push_storage import MARKER, PushCipher, master_key, metadata, verified_material

HEADER = b"codex-rc combined backup\x00\x01"
CHUNK = 1024 * 1024
LOCAL = "local/remember-sessions.sqlite3"
CENTRAL = "central/central.sqlite3"
REQUIRED = {LOCAL, CENTRAL, "central/session-key", "local/access-token", "manifest.json"}
FILES = REQUIRED | {
    "central/vault-key",
    "local/local-push.key",
    "local/web-account.json",
    "references/local.toml",
    "references/central.toml",
    "tls/server.crt",
    "tls/server.key",
    "central/ssh_known_hosts",
}


def db_copy(path, destination):
    with (
        closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(destination)) as dst,
    ):
        src.backup(dst)
        destination.chmod(0o600)
        if (
            dst.execute("PRAGMA quick_check").fetchone() != ("ok",)
            or dst.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("Combined backup database validation failed.")


def hashed_rows(db, sql):
    digest = hashlib.sha256()
    count = 0
    for row in db.execute(sql):
        digest.update(json.dumps(tuple(row), separators=(",", ":")).encode() + b"\n")
        count += 1
    return {"count": count, "digest": digest.hexdigest()}


def watermarks(db, mode):
    queries = (
        {
            "disabledUsers": "SELECT id FROM users WHERE enabled=0 ORDER BY id",
            "revokedDevices": "SELECT id,revoked_at FROM devices WHERE revoked_at IS NOT NULL ORDER BY id",
            "revokedBindings": "SELECT id FROM approved_bindings WHERE enabled=0 ORDER BY id",
            "unknown": "SELECT target_id,operation_id FROM central_operations WHERE state='unknown' AND reviewed_at IS NULL ORDER BY target_id,operation_id",
        }
        if mode == "central"
        else {
            "revokedDevices": "SELECT id FROM devices WHERE revoked!=0 ORDER BY id",
            "unknown": "SELECT id FROM operations WHERE state='unknown' ORDER BY id",
        }
    )
    if mode == "central" and db.execute("PRAGMA user_version").fetchone()[0] >= 14:
        queries["sharedClaims"] = (
            "SELECT fingerprint,operation_id FROM native_interaction_claims ORDER BY fingerprint"
        )
    return {name: hashed_rows(db, sql) for name, sql in queries.items()}


def capture(stage, local, central, profile, build):
    paths = {CENTRAL: central.database, LOCAL: local.session_db}
    (stage / "local").mkdir(mode=0o700)
    (stage / "central").mkdir(mode=0o700)
    # The readers snapshot both databases while independent write reservations exclude new commits.
    # Release both reservations before packaging or encrypting large archives.
    initialized = local.session_db.exists()
    with ExitStack() as stack:
        connections = {}
        for name, path in sorted(paths.items(), key=lambda pair: str(pair[1].resolve())):
            if name == LOCAL and not initialized:
                Auth(local.token, stage / LOCAL, mode=local.auth_mode, account=local.local_account).close()
                path = stage / LOCAL
            private_file(path)
            db = stack.enter_context(
                closing(sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True, timeout=5))
            )
            db.execute("BEGIN IMMEDIATE")
            connections[name] = db
            table = "central_operations" if name == CENTRAL else "operations"
            if db.execute(
                f"SELECT 1 FROM {table} WHERE state IN ('submitting','awaiting_confirmation') LIMIT 1"
            ).fetchone():
                raise ValueError("Complete or reconcile in-flight operations before the combined snapshot.")
        for name, path in paths.items():
            if name != LOCAL or initialized:
                db_copy(path, stage / name)
        version, vault = inspect_database(stage / CENTRAL)
        _copy_private(central.database.parent / "session-key", stage / "central/session-key")
        if vault:
            verify_vault_key(stage / CENTRAL, central.database.parent)
        if (central.database.parent / "vault-key").exists():
            _copy_private(central.database.parent / "vault-key", stage / "central/vault-key")
        _write_private(stage / "local/access-token", local.token.encode())
        if local.auth_mode == "password":
            _copy_private(local.local_account_path, stage / "local/web-account.json")
        if metadata(connections[LOCAL], MARKER):
            key = master_key(local.session_db, create=False)
            verified_material(connections[LOCAL], PushCipher(key))
            _write_private(stage / "local/local-push.key", key)
        schema_local = connections[LOCAL].execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        key_versions = {"vault": 1, "webSession": 1}
        if version >= 16:
            key_versions["vault"] = (
                connections[CENTRAL].execute("SELECT active FROM vault_manifest").fetchone()[0]
            )
            row = connections[CENTRAL].execute("SELECT version FROM web_auth_key").fetchone()
            if row:
                key_versions["webSession"] = row[0]
        keys = {
            mode: watermarks(connections[name], mode)
            for mode, name in (("local", LOCAL), ("central", CENTRAL))
        }
        captured_at = time()
    (stage / "references").mkdir(mode=0o700)
    (stage / "tls").mkdir(mode=0o700)
    _write_private(stage / "tls/server.crt", local.tls_cert.read_bytes())
    _copy_private(local.tls_key, stage / "tls/server.key")
    for mode, path in (("local", profile.local), ("central", profile.central)):
        _write_private(stage / f"references/{mode}.toml", path.read_bytes())
    if central.ssh_hosts:
        pins = "".join(
            f"[{host}]:{port} {key.strip()}\n" for (host, port), key in sorted(central.ssh_hosts.items())
        )
        _write_private(stage / "central/ssh_known_hosts", pins.encode())
    manifest = {
        "format": 1,
        "capturedAt": captured_at,
        "build": build,
        "localInitialized": initialized,
        "schema": {"local": schema_local, "central": version},
        "keys": key_versions,
        "watermarks": keys,
        "localOwner": str(profile.owner) if profile.owner else None,
        "localAuth": local.auth_mode,
        "configRefs": {"local": "references/local.toml", "central": "references/central.toml"},
    }
    _write_private(
        stage / "manifest.json", json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    )
    return manifest


def transfer(source, destination, transform, length):
    while length:
        data = source.read(min(length, CHUNK))
        if not data:
            raise ValueError("Incomplete combined archive.")
        destination.write(transform.update(data))
        length -= len(data)
    destination.write(transform.finalize())


def seal(stage, tarpath, output, key):
    with tarfile.open(tarpath, "w") as tar:
        for name in sorted(FILES):
            if (stage / name).exists():
                tar.add(stage / name, arcname=name, recursive=False)
    nonce = secrets.token_bytes(12)
    transform = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    transform.authenticate_additional_data(HEADER)
    with tarpath.open("rb") as source, output.open("xb") as dest:
        output.chmod(0o600)
        dest.write(HEADER + nonce)
        transfer(source, dest, transform, tarpath.stat().st_size)
        dest.write(transform.tag)
        dest.flush()
        os.fsync(dest.fileno())


def unpack(archive, stage, key):
    private_file(archive)
    length = archive.stat().st_size - len(HEADER) - 12 - 16
    if length < 1:
        raise ValueError("Incomplete combined archive.")
    tarpath = stage / "payload"
    with archive.open("rb") as source, tarpath.open("xb") as plain:
        if source.read(len(HEADER)) != HEADER:
            raise ValueError("Unknown combined archive format.")
        nonce = source.read(12)
        source.seek(-16, os.SEEK_END)
        transform = Cipher(algorithms.AES(key), modes.GCM(nonce, source.read(16))).decryptor()
        transform.authenticate_additional_data(HEADER)
        source.seek(len(HEADER) + 12)
        try:
            transfer(source, plain, transform, length)
        except InvalidTag:
            raise ValueError("Combined archive authentication failed.") from None
    # No entry is interpreted until the entire ciphertext authenticates.
    seen = set()
    with tarfile.open(tarpath, "r:") as tar:
        for member in tar:
            if member.name not in FILES or member.name in seen or not member.isfile():
                raise ValueError("Unexpected combined archive entry.")
            seen.add(member.name)
            path = stage / member.name
            path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            with path.open("xb") as dest:
                path.chmod(0o600)
                shutil.copyfileobj(tar.extractfile(member), dest, CHUNK)
    tarpath.unlink()
    if not REQUIRED <= seen:
        raise ValueError("Incomplete combined archive manifest.")
    manifest = json.loads((stage / "manifest.json").read_bytes())
    if manifest.get("format") != 1:
        raise ValueError("Unexpected combined manifest.")
    return manifest


def verify_stage(stage, manifest):
    version, has_vault = inspect_database(stage / CENTRAL)
    if version != manifest["schema"]["central"]:
        raise ValueError("Central schema differs from manifest.")
    if has_vault:
        verify_vault_key(stage / CENTRAL, stage / "central")
    for mode, name in (("local", LOCAL), ("central", CENTRAL)):
        with closing(sqlite3.connect((stage / name).as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            if watermarks(db, mode) != manifest["watermarks"][mode]:
                raise ValueError("Combined authorization or operation checkpoint differs.")
            if (
                mode == "central"
                and manifest["localOwner"]
                and db.execute("SELECT 1 FROM users WHERE id=?", (manifest["localOwner"],)).fetchone() is None
            ):
                raise ValueError("Combined archive Local owner does not exist.")
            if mode == "central" and version >= 16:
                session_key(db, read_key(stage / "central/session-key"))
            if mode == "local":
                if (
                    db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                    or db.execute("PRAGMA foreign_key_check").fetchone()
                ):
                    raise ValueError("Local database validation failed.")
                if (
                    db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
                    != manifest["schema"]["local"]
                ):
                    raise ValueError("Local schema differs from manifest.")
                if metadata(db, MARKER):
                    verified_material(db, PushCipher(master_key(stage / name, create=False)))
    if manifest["localAuth"] == "password":
        read_local_account(stage / "local/web-account.json")


def make_archive(local, central, profile, build, directory, recovery_key):
    directory = directory.absolute()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    validate_private_dir(directory)
    validate_private_dir(recovery_key.parent)
    if recovery_key.parent.resolve().is_relative_to(directory.resolve()):
        raise ValueError("Keep the recovery key outside the archive directory.")
    if not recovery_key.exists():
        if any(directory.glob("*.rcb")):
            raise ValueError("Restore the existing combined recovery key.")
        with TemporaryDirectory(dir=recovery_key.parent) as tmp:
            new_key = Path(tmp) / "key"
            _write_private(new_key, secrets.token_bytes(32))
            try:
                os.link(new_key, recovery_key)
            except FileExistsError:
                pass
            _fsync_dir(recovery_key.parent)
    key = read_key(recovery_key)
    with (
        TemporaryDirectory(dir=central.database.parent) as tmp,
        TemporaryDirectory(dir=directory) as encrypted_output,
    ):
        root = Path(tmp)
        stage = root / "snapshot"
        stage.mkdir(mode=0o700)
        capture(stage, local, central, profile, build)
        sealed = Path(encrypted_output) / "sealed"
        seal(stage, root / "source.tar", sealed, key)
        check = root / "check"
        check.mkdir(mode=0o700)
        verify_stage(check, unpack(sealed, check, key))
        final = directory / f"combined-{time_ns()}.rcb"
        os.link(sealed, final)
        _fsync_dir(directory)
        return final


def restore_archive(archive, keyfile, *, destination=None, compare=None):
    started = monotonic()
    archive = archive.absolute()
    key = read_key(keyfile)
    if destination is not None:
        destination = destination.absolute()
        if destination.exists() or destination.is_symlink():
            raise ValueError("Recovery requires a new private directory.")
    parent = destination.parent if destination is not None else archive.parent
    validate_private_dir(parent)
    with TemporaryDirectory(dir=parent if destination is not None else None) as tmp:
        stage = Path(tmp) / "rehearsal"
        stage.mkdir(mode=0o700)
        manifest = unpack(archive, stage, key)
        verify_stage(stage, manifest)
        result = {k: manifest[k] for k in ("capturedAt", "schema", "keys", "build")}
        if compare is not None:
            changed = {}
            for mode, path in zip(("local", "central"), compare):
                private_file(path)
                with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)) as db:
                    db.execute("BEGIN")
                    observed = watermarks(db, mode)
                changed[mode] = sorted(
                    k for k, v in observed.items() if manifest["watermarks"][mode].get(k) != v
                )
            result["changedSinceSnapshot"] = changed
        result["snapshotAgeSeconds"] = max(0, round(time() - manifest["capturedAt"], 3))
        if destination is None:
            result["verificationSeconds"] = round(monotonic() - started, 3)
            return result
        if compare is not None and any(changed.values()):
            raise ValueError(
                "Authorization or unknown operations changed after the checkpoint. Reconcile before staging."
            )
        checkpoint = str(uuid4())
        repo = CentralRepository(stage / CENTRAL)
        with repo.db(write=True) as db:
            db.execute("UPDATE devices SET revoked_at=? WHERE revoked_at IS NULL", (time(),))
            db.execute("DELETE FROM web_sessions")
            db.execute("DELETE FROM candidate_credentials")
            db.execute("DELETE FROM account_tickets")
            repo.clear_recovery(db)
            quarantine(db, checkpoint)
            db.execute(
                "UPDATE central_operations SET state='unknown',updated_at=? WHERE state IN ('submitting','awaiting_confirmation')",
                (time(),),
            )
        account = (
            read_local_account(stage / "local/web-account.json")
            if manifest["localAuth"] == "password"
            else None
        )
        auth = Auth(
            (stage / "local/access-token").read_text(),
            stage / LOCAL,
            mode=manifest["localAuth"],
            account=account,
        )
        with auth.db() as db:
            quarantine(db, checkpoint)
            db.execute("UPDATE devices SET revoked=1")
            db.execute("DELETE FROM remembered")
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='push_subscriptions'").fetchone():
                db.execute("DELETE FROM push_subscriptions")
        auth.close()
        # Never activate the stored profile references or touch the source instance.
        if destination.exists() or destination.is_symlink():
            raise ValueError("Recovery directory already exists.")
        # Linux renameat2(RENAME_NOREPLACE) publishes the complete directory without a check/rename race.
        rename = ctypes.CDLL(None, use_errno=True).renameat2
        if rename(-100, os.fsencode(stage), -100, os.fsencode(destination), 1) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
        _fsync_dir(parent)
        result["authorization"] = "isolated"
        result["stagingSeconds"] = round(monotonic() - started, 3)
        return result
