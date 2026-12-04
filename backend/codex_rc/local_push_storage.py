"""Authenticated Local push records and offline migration of legacy private SQLite data."""

import argparse
import base64
from contextlib import closing
import hmac
import os
from pathlib import Path
import secrets
import sqlite3
import stat
from tempfile import NamedTemporaryFile
from time import time_ns

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .instance import instance_locks

MARKER = "local_push_cipher"
VAPID = "vapid_private_key"
PREFIX = "rc-push-v1."


class PushStorageError(ValueError):
    pass


def private_entry(path, *, directory=False):
    st = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise PushStorageError("Local push requires files and a directory private to the service user.")


def master_key(database, *, create):
    directory = database.parent
    private_entry(directory, directory=True)
    path = directory / "local-push.key"
    if create and not path.exists():
        with NamedTemporaryFile(dir=directory) as temporary:
            temporary.write(secrets.token_bytes(32))
            temporary.flush()
            os.fsync(temporary.fileno())
            try:
                os.link(temporary.name, path)
            except FileExistsError:
                pass
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as keyfile:
            st = os.fstat(keyfile.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
                raise PushStorageError("Local push key permissions are invalid.")
            key = keyfile.read(33)
    except FileNotFoundError:
        raise PushStorageError("Restore the original Local push key.") from None
    if len(key) != 32:
        raise PushStorageError("Local push key length is invalid.")
    return key


def metadata(db, name):
    row = db.execute("SELECT value FROM rc_metadata WHERE key=?", (name,)).fetchone()
    return row[0] if row else None


class PushCipher:
    def __init__(self, key):
        self.cipher = AESGCM(hmac.digest(key, b"codex-rc-local-push-storage-v1", "sha256"))

    def seal(self, scope, raw):
        nonce = secrets.token_bytes(12)
        data = self.cipher.encrypt(nonce, raw.encode(), scope.encode())
        return PREFIX + base64.urlsafe_b64encode(nonce + data).decode()

    def open(self, scope, sealed):
        try:
            if not isinstance(sealed, str) or not sealed.startswith(PREFIX):
                raise ValueError()
            data = base64.b64decode(sealed[len(PREFIX) :], altchars=b"-_", validate=True)
            return self.cipher.decrypt(data[:12], data[12:], scope.encode()).decode()
        except (ValueError, InvalidTag):
            raise PushStorageError("Local push data or its encryption key could not be verified.") from None

    def mark(self, db):
        db.execute("INSERT INTO rc_metadata(key,value) VALUES(?,?)", (MARKER, self.seal("format", "1")))

    def verify(self, db):
        if self.open("format", metadata(db, MARKER)) != "1":
            raise PushStorageError("Unknown Local push format.")
        sealed = metadata(db, VAPID)
        if sealed is None:
            raise PushStorageError("Restore the saved Local VAPID identity.")
        return self.open("vapid", sealed)


def verified_material(db, cipher):
    from py_vapid import Vapid
    from .notifications import Subscription

    try:
        private = cipher.verify(db) if cipher else metadata(db, VAPID)
        Vapid.from_pem(private.encode())
        for device, data in db.execute("SELECT device,data FROM push_subscriptions"):
            raw = cipher.open("subscription:" + device, data) if cipher else data
            Subscription.model_validate_json(raw)
        return private
    except Exception:
        raise PushStorageError("Local push material is incomplete or invalid.") from None


def open_store(auth, db):
    marker = metadata(db, MARKER)
    if marker is None and (
        metadata(db, VAPID) is not None or db.execute("SELECT 1 FROM push_subscriptions LIMIT 1").fetchone()
    ):
        raise PushStorageError("Migrate legacy Local push data with migrate-local-push.")
    if auth.db_path is None:
        if not hasattr(auth, "push_memory_key"):
            auth.push_memory_key = secrets.token_bytes(32)
        key = auth.push_memory_key
    else:
        key = master_key(auth.db_path, create=marker is None)
    cipher = PushCipher(key)
    if marker is not None:
        return cipher, verified_material(db, cipher)
    cipher.mark(db)
    return cipher, None


def snapshot(database, source):
    directory = database.parent / "push-migration-snapshots"
    directory.mkdir(mode=0o700, exist_ok=True)
    private_entry(directory, directory=True)
    path = directory / f"before-{time_ns()}.sqlite3"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path)) as dest:
        source.backup(dest)
        if dest.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise PushStorageError("Local push migration snapshot failed verification.")


def migrate_private_push(database):
    private_entry(database.parent, directory=True)
    private_entry(database)
    with (
        instance_locks(database),
        closing(sqlite3.connect(database.absolute().as_uri() + "?mode=rw", uri=True)) as db,
    ):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rc_metadata'").fetchone():
            raise PushStorageError("The supplied database is not initialized Local state.")
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='push_subscriptions'"
        ).fetchone():
            return "empty"
        marker = metadata(db, MARKER)
        pem = metadata(db, VAPID)
        if (
            marker is None
            and pem is None
            and not db.execute("SELECT 1 FROM push_subscriptions LIMIT 1").fetchone()
        ):
            return "empty"
        if marker is None:
            verified_material(db, None)
            snapshot(database, db)
        cipher = PushCipher(master_key(database, create=marker is None))
        if marker is not None:
            verified_material(db, cipher)
        else:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA journal_size_limit=0")
            with db:
                db.execute("BEGIN IMMEDIATE")
                private = verified_material(db, None)
                for device, data in db.execute("SELECT device,data FROM push_subscriptions").fetchall():
                    db.execute(
                        "UPDATE push_subscriptions SET data=? WHERE device=?",
                        (cipher.seal("subscription:" + device, data), device),
                    )
                db.execute(
                    "UPDATE rc_metadata SET value=? WHERE key=?", (cipher.seal("vapid", private), VAPID)
                )
                cipher.mark(db)
        if db.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] != 0:
                raise PushStorageError(
                    "Encrypted migration committed; repeat cleanup after other readers close."
                )
        return "migrated" if marker is None else "verified"


def migration_cli(argv):
    parser = argparse.ArgumentParser(prog="codex-rc migrate-local-push")
    parser.add_argument("--database", type=Path, required=True)
    state = migrate_private_push(parser.parse_args(argv).database.expanduser().absolute())
    print("Local push storage:", state)
    return 0
