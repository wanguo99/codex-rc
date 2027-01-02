"""Verify real Rust responses against the existing Python v2 route models."""

from functools import cache
from pathlib import Path
import re
import tempfile
from typing import Literal

from fastapi.routing import APIRoute
from pydantic import TypeAdapter, ValidationError

from codex_rc.server.config import ServerConfig
from codex_rc.server.schemas import ApprovalList, ApprovalView, ConnectionStatus, SSHHostConfirmation
from codex_rc.server.web import create_app


# Only the Rust server knows about Mac pins. Keep these extensions in the
# isolated test client, without editing the Python API or generated web types.
class MacBinding(ApprovalView):
    sshPlatform: Literal["macos"]
    socketPath: Literal["macos-default"]


class MacStatus(ConnectionStatus):
    binding: MacBinding


class MacBindings(ApprovalList):
    items: list[ApprovalView | MacBinding]


class MacHost(SSHHostConfirmation):
    sshPlatform: Literal["macos"]
    confirmationId: None = None
    fingerprint: None = None


MAC_MODELS = {
    ApprovalList: MacBindings,
    ConnectionStatus: ConnectionStatus | MacStatus,
    SSHHostConfirmation: SSHHostConfirmation | MacHost,
}


@cache
def routes():
    # Never start the reference application or use a developer's profile.
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        cfg = ServerConfig(
            p / "db", bytes(32), frozenset({"https://localhost:6202"}), p / "cert", p / "key", p
        )
        registered = [
            (
                route.path,
                route.path_regex,
                route.methods,
                route.status_code or 200,
                TypeAdapter(MAC_MODELS.get(route.response_model, route.response_model))
                if route.response_model
                else None,
            )
            for route in create_app(cfg).routes
            if isinstance(route, APIRoute) and route.path.startswith("/api/v2/")
        ]
        path = "/api/v2/enroll-macos-ssh"
        registered.append((path, re.compile(re.escape(path)), {"POST"}, 201, TypeAdapter(MacStatus)))
        return registered


checked = set()
placeholders = set()
issues = set()


def validate(response):
    if not response.is_success or not response.request.url.path.startswith("/api/v2/"):
        return
    method = response.request.method
    for path, pattern, methods, code, adapter in routes():
        if method not in methods or not pattern.fullmatch(response.request.url.path):
            continue
        seen = placeholders if response.headers.get("x-rc-stub") == "true" else checked
        seen.add((method, path))
        if response.status_code != code:
            issues.add((method, path, f"expected {code}, received {response.status_code}"))
        if adapter is not None:
            try:
                adapter.validate_json(response.content, strict=True)
            except ValidationError as exc:
                # Never print response data, request bodies or credential fields.
                for item in exc.errors(include_input=False, include_url=False):
                    issues.add((method, path, str(item["loc"]), item["type"]))
        return
    raise AssertionError(f"Unregistered successful v2 {method} response")


def sync_response(response):
    response.read()
    validate(response)


async def async_response(response):
    await response.aread()
    validate(response)


def finish():
    assert checked
    if issues:
        raise AssertionError(sorted(issues))
    print(f"PASS: {len(checked)} v2 HTTP operations validated against the reference route models")
    if placeholders:
        print(f"PASS: {len(placeholders)} separately marked placeholder response shapes")


def verify_test_store(root, fixture, password):
    """Verify only the synthetic store between two launches. Never run migrations."""
    from contextlib import closing
    import hashlib
    import json
    import secrets
    import sqlite3

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from codex_rc.passwords import needs_upgrade, verify_password
    from codex_rc.server.repository import APPLICATION_ID, SCHEMA_VERSION
    from codex_rc.server.vault import CredentialVault, read_vault_key

    database = root / "central.sqlite3"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        assert db.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        encoded = db.execute("SELECT password_hash FROM users WHERE username='admin'").fetchone()[0]
        assert not needs_upgrade(encoded) and verify_password(password, encoded)
        stored = db.execute("SELECT * FROM target_passwords").fetchone()
        binding = db.execute("SELECT * FROM approved_bindings WHERE id=?", (stored["binding_id"],)).fetchone()
        aad = CredentialVault.password_aad(binding, stored["target_id"], stored["revision"])
        cipher = AESGCM(read_vault_key(root))
        assert secrets.compare_digest(
            cipher.decrypt(stored["nonce"], stored["ciphertext"], aad), fixture.password.encode()
        )
        recovery = db.execute(
            "SELECT * FROM target_recovery WHERE target_id=?", (stored["target_id"],)
        ).fetchone()
        assert recovery["password_revision"] == stored["revision"] and recovery["policy"] == "enabled"
        wire = json.dumps([binding["id"], [fixture.account, "team"]]).encode()
        assert recovery["binding_digest"] == hashlib.sha256(wire).hexdigest()
    print("PASS: read-only Python validation of isolated Rust schema, password hash, vault and recovery")
