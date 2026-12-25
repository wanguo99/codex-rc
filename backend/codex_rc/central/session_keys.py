"""Rotate only the browser session digest secret while retaining other data keys."""

import argparse
import hmac
import json
from pathlib import Path
import secrets
from time import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..instance import instance_locks
from .config import private_file, read_key, validate_private_dir
from .repository import CentralRepository


def cipher(key):
    return AESGCM(hmac.digest(key, b"central:web-session-key-wrap:v1", "sha256"))


def active(db, root):
    row = db.execute("SELECT version,nonce,wrapped FROM web_auth_key WHERE id=1").fetchone()
    if row is None:
        return 1, root
    try:
        key = cipher(root).decrypt(row["nonce"], row["wrapped"], str(row["version"]).encode())
        if len(key) != 32:
            raise ValueError()
    except (ValueError, TypeError, InvalidTag):
        raise ValueError("Codex RC session digest key authentication failed.") from None
    return row["version"], key


def rotate(database, expected):
    if not 1 <= expected < 2**31:
        raise ValueError("Invalid expected session key version.")
    validate_private_dir(database.parent)
    private_file(database)
    with instance_locks(database):
        root = read_key(database.parent / "session-key")
        repo = CentralRepository(database)
        with repo.db(write=True) as db:
            version, _ = active(db, root)
            if version == expected + 1:
                return {"version": version, "revokedDevices": 0}
            if version != expected:
                raise ValueError("Session key version changed.")
            nonce = secrets.token_bytes(12)
            wrapped = cipher(root).encrypt(nonce, secrets.token_bytes(32), str(version + 1).encode())
            db.execute(
                """INSERT INTO web_auth_key(id,version,nonce,wrapped) VALUES(1,?,?,?) ON CONFLICT(id)
                       DO UPDATE SET version=excluded.version,nonce=excluded.nonce,wrapped=excluded.wrapped""",
                (version + 1, nonce, wrapped),
            )
            count = db.execute("UPDATE devices SET revoked_at=? WHERE revoked_at IS NULL", (time(),)).rowcount
            db.execute("DELETE FROM web_sessions")
            repo.audit_event(db, None, "web_sessions.rotate", "success")
        return {"version": version + 1, "revokedDevices": count}


def rotation_cli(argv):
    parser = argparse.ArgumentParser(prog="codex-rc rotate-web-sessions")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--from-version", type=int, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(rotate(args.database.expanduser().absolute(), args.from_version)))
    return 0
