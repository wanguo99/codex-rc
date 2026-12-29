"""P6-01 F24-043. Bidirectional format-1 checks on disposable offline copies."""

import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from codex_rc.server.backup import backup_state, snapshot_database, verify_backup
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.session_keys import rotate
from codex_rc.server.vault import CredentialVault, initialize_vault_key
from codex_rc.server.registry import TargetRegistry
from test_rust_admin_cli import INIT, USER, invoke
from test_rust_key_status import check, command, isolated

DB = "central.sqlite3"
ENVELOPE = "key-envelope"
MANIFEST = "manifest.json"
RECOVERY = "backup-key"
PERSONAL = DB + ".personal.sqlite3"
COMPANION = "rust-snapshot.json"


def seal(binary, state, stage, *, ok=True):
    result = command(binary, "backup-keys", "--data-dir", state, "--backup-dir", stage, "--seal", ok=ok)
    if ok:
        check(result == dict(format=1, schema=SCHEMA_VERSION, keysVerified=True), "seal result")


def verify(binary, stage, key, *, schema=SCHEMA_VERSION, ok=True):
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in stage.iterdir()}
    result = command(binary, "backup-keys", "--backup-dir", stage, "--recovery-key", key, ok=ok)
    if ok:
        check(result == dict(format=1, schema=schema, keysVerified=True), "verify result")
    after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in stage.iterdir()}
    check(before == after, "verification changed snapshot")


def stage_copy(state, name):
    stage = state / "backups" / name
    stage.mkdir(mode=0o700)
    snapshot_database(state / DB, stage / DB)
    return stage


def rust_to_python(binary, root):
    state = root / "rust"
    invoke(binary, [INIT, "--data-dir", state], prompts=[(USER, "fixture")], policy="random", ok=True)
    (state / "backups").mkdir(mode=0o700)
    stages = [stage_copy(state, f"stage-{index}") for index in range(4)]
    key = state / RECOVERY
    check(not key.exists(), "unexpected bootstrap recovery key")
    with ThreadPoolExecutor(max_workers=len(stages)) as workers:
        list(workers.map(lambda stage: seal(binary, state, stage), stages))
    original = key.read_bytes()
    check(len(original) == 32 and key.stat().st_mode & 0o777 == 0o600, "private recovery key")
    for name in ("session-key", "vault-key"):
        check(original != (state / name).read_bytes(), "independent key")
    for stage in stages:
        check({p.name for p in stage.iterdir()} == {DB, MANIFEST, ENVELOPE}, "snapshot contents")
        check(all(p.stat().st_mode & 0o077 == 0 for p in stage.iterdir()), "private snapshot")
        check(verify_backup(stage, key) == SCHEMA_VERSION, "Python restore of Rust envelope")
        verify(binary, stage, key)
    check(len({(stage / ENVELOPE).read_bytes() for stage in stages}) == len(stages), "nonce reuse")
    seal(binary, state, stages[0], ok=False)
    key.chmod(0o644)
    verify(binary, stages[0], key, ok=False)
    key.chmod(0o600)
    for bad in (os.urandom(32), b"", os.urandom(31), os.urandom(33)):
        key.write_bytes(bad)
        verify(binary, stages[0], key, ok=False)
    key.write_bytes(original)
    rejected = stage_copy(state, "rejected")
    for name in ("session-key", "vault-key", "rust-preview-v1"):
        path = state / name
        saved = path.read_bytes()
        path.write_bytes(os.urandom(len(saved)))
        seal(binary, state, rejected, ok=False)
        path.write_bytes(saved)
    key.unlink()
    verify(binary, stages[0], key, ok=False)
    seal(binary, state, rejected, ok=False)
    check(not key.exists() and {p.name for p in rejected.iterdir()} == {DB}, "lost recovery key")


def python_snapshots(state, *, vault):
    initialize_private_directory(state)
    repo = StateRepository(state / DB)
    repo.bootstrap_admin("private-fixture", "private-fixture")
    if vault:
        registry = TargetRegistry(repo)
        CredentialVault(registry, initialize_vault_key(registry, state))
    rotate(repo.path, 1)
    older = backup_state(state)
    with repo.db(write=True) as db:
        repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
    first = backup_state(state)
    with closing(sqlite3.connect(repo.path)) as db, db:
        db.execute("UPDATE users SET username='private-fixture-next'")
    return older, first, backup_state(state)


def python_to_rust(binary, root):
    for vault in (False, True):
        state = root / ("vault" if vault else "empty")
        key = state / RECOVERY
        older, first, second = python_snapshots(state, vault=vault)
        verify(binary, older, key, schema=18)
        verify(binary, first, key)
        verify(binary, second, key)
        manifest = (first / MANIFEST).read_bytes()
        original = (first / ENVELOPE).read_bytes()
        for replacement in (b"", b"X" * 27, b"X" * 4097, original[:-1], (second / ENVELOPE).read_bytes()):
            change_envelope(first, replacement)
            verify(binary, first, key, ok=False)
        # Even valid tags and recomputed checksums cannot excuse a wrong
        # key inventory, a mismatched vault marker or an invalid session wrap.
        material = {"session-key": b64encode((state / "session-key").read_bytes()).decode()}
        if vault:
            material["vault-key"] = b64encode((state / "vault-key").read_bytes()).decode()
        wrong = b64encode(os.urandom(32)).decode()
        invalid = [
            {},
            material | {"unknown": wrong},
            material | {"session-key": wrong},
            material | {"session-key": b64encode(os.urandom(31)).decode()},
            material | {"vault-key": None},
        ]
        if vault:
            invalid.extend([{"session-key": material["session-key"]}, material | {"vault-key": wrong}])
        for payload in invalid:
            digest = sha256((first / DB).read_bytes()).hexdigest()
            aad = f"codex-rc:central-backup:v1:{SCHEMA_VERSION}:{digest}".encode()
            nonce = os.urandom(12)
            encrypted = AESGCM(key.read_bytes()).encrypt(nonce, json.dumps(payload).encode(), aad)
            change_envelope(first, nonce + encrypted)
            verify(binary, first, key, ok=False)
        (first / ENVELOPE).write_bytes(original)
        decoded = json.loads(manifest)
        for value in (
            b" " * 65537,
            json.dumps(decoded | {"schema": 24}).encode(),
            json.dumps(decoded | {"format": 2}).encode(),
            json.dumps(decoded | {"files": decoded["files"] | {"extra": "0" * 64}}).encode(),
            (second / MANIFEST).read_bytes(),
        ):
            (first / MANIFEST).write_bytes(value)
            verify(binary, first, key, ok=False)
        (first / MANIFEST).write_bytes(manifest)
        verify(binary, first, key)
        # Python's three files remain sufficient for envelope verification.
        # A partial Rust sidecar, or a forged pair, must never be silently ignored.
        for extra in (COMPANION, PERSONAL):
            file = first / extra
            file.write_bytes(b"{}")
            file.chmod(0o600)
            verify(binary, first, key, ok=False)
        (first / COMPANION).unlink()
        verify(binary, first, key, ok=False)
        (first / PERSONAL).unlink()
        verify(binary, first, key)


def change_envelope(directory, envelope):
    path = directory / MANIFEST
    manifest = json.loads(path.read_bytes())
    manifest["files"][ENVELOPE] = sha256(envelope).hexdigest()
    path.write_text(json.dumps(manifest))
    (directory / ENVELOPE).write_bytes(envelope)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with isolated() as root:
        rust_to_python(binary, root)
        python_to_rust(binary, root)
    print("F24-043 bidirectional key envelope checks passed")
