"""F24-117..120. Offline Rust/Python vault interoperability. No SSH connections."""

import argparse
from contextlib import closing
from pathlib import Path
import secrets
import shutil
import sqlite3
from time import time

import asyncssh

from codex_rc.instance import instance_locks
from codex_rc.recovery import quarantine
from codex_rc.server.backup import verify_backup
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.vault import CredentialVault, VaultUnavailable, read_vault_key
from codex_rc.server.vault_rotation import rotate_vault
from test_rust_admin_cli import INIT, USER, invoke
from test_rust_backup_keys import DB, PERSONAL, RECOVERY
from test_rust_key_status import check, command, compare, isolated

ROTATE = "rotate-vault"
PENDING = "vault-key.next-2"


def rotate(binary, database, version, *options, remaining=0, ok=True):
    report = command(binary, ROTATE, "--database", database, "--from-version", str(version), *options, ok=ok)
    if ok:
        check(
            report
            == {
                "version": version if remaining else version + 1,
                "remaining": remaining,
                "complete": not remaining,
            },
            "unexpected vault rotation report",
        )


def populate(state):
    repo = StateRepository(state / DB)
    user = repo.create_user("fixture-member", "synthetic-hash")
    digest = "synthetic-device"
    repo.issue(user["id"], "synthetic-hash", digest, time() + 3600)
    owner = repo.identity(digest)
    registry = TargetRegistry(repo)
    host = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
    binding = ApprovedSSHBinding("127.0.0.1", 2222, "fixture", "/fixture/approved.sock", host)
    target = registry.claim(owner, registry.approve(owner.user_id, "Fixture", binding))
    vault = CredentialVault(registry, read_vault_key(state))
    active = vault.generate(owner, target, 0)
    candidate = vault.prepare_rotation(owner, target, 1)
    password = "private-fixture-" + secrets.token_hex(12)
    with repo.db(write=True) as db:
        prepared = vault.prepare_password(db, owner, target, password)
        vault.commit_password(db, owner, target, prepared)
        db.execute(
            "INSERT INTO account_recovery(user_id,code_digest) VALUES (?,'private-fixture')", (owner.user_id,)
        )
    return registry, owner, target, active, candidate, prepared.revision, password


def readable(state, records, old):
    registry, owner, target, active, candidate, revision, password = records
    check(registry.repo.identity("synthetic-device") is not None, "web session invalidated")
    try:
        CredentialVault(registry, old)
    except VaultUnavailable:
        pass
    else:
        raise AssertionError("superseded key accepted")
    vault = CredentialVault(registry, read_vault_key(state))
    for number, identity, entry in [(1, None, active), (2, candidate["id"], candidate)]:
        key = vault.load_for_connection(owner, target, number, identity).key
        check(
            vault.canonical_public(key.export_public_key().decode()) == entry["publicKey"], "SSH key changed"
        )
    check(vault.load_password(owner, target, revision).secret == password, "saved password changed")
    with StateRepository.inspect(state / DB) as db:
        row = db.execute(
            "SELECT code_digest FROM account_recovery WHERE user_id=?", (owner.user_id,)
        ).fetchone()
        check(row and row[0] == "private-fixture", "account recovery changed")


def history(state):
    with StateRepository.inspect(state / DB) as db:
        rows = db.execute(
            """SELECT action,outcome,seq,event_key,user_id,device_id,object_id
               FROM audit WHERE action LIKE 'vault.rotate.%' ORDER BY seq"""
        ).fetchall()
        for action, result, seq, event, user, device, obj in rows:
            check(result == "success" and seq > 0 and len(event) == 32, "invalid rotation audit")
            check(user is None and device is None and obj is None, "unexpected audit identity")
        return [row[0] for row in rows]


def rejected(binary, root, state):
    for index, sql in enumerate(
        [
            "DELETE FROM vault_metadata",
            "UPDATE vault_metadata SET key_check=zeroblob(36)",
            "UPDATE vault_manifest SET pending=2",
            "UPDATE target_credentials SET key_version=9",
            "PRAGMA user_version=24",
            "CREATE TRIGGER deny BEFORE INSERT ON audit BEGIN SELECT RAISE(IGNORE); END",
        ]
    ):
        copy = shutil.copytree(state, root / f"invalid-{index}")
        path = copy / DB
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(sql)
        before = path.read_bytes(), read_vault_key(copy)
        rotate(binary, path, 1, ok=False)
        check(before == (path.read_bytes(), read_vault_key(copy)), "invalid rotation changed state")

    for name in ("rust-preview-v1", PERSONAL, "session-key", "vault-key", RECOVERY):
        copy = shutil.copytree(state, root / ("invalid-" + name))
        (copy / name).write_bytes(secrets.token_bytes(31))
        before = (copy / DB).read_bytes()
        rotate(binary, copy / DB, 1, ok=False)
        check((copy / DB).read_bytes() == before and not (copy / PENDING).exists(), "invalid private profile")

    copy = shutil.copytree(state, root / "isolated")
    with closing(sqlite3.connect(copy / DB)) as db, db:
        quarantine(db, "fixture")
    rotate(binary, copy / DB, 1, ok=False)
    check(not (copy / PENDING).exists(), "isolated recovery was modified")


def exercise(binary, root):
    state = root / "private-fixture"
    invoke(binary, [INIT, "--data-dir", state], prompts=[(USER, "fixture")], policy="random", ok=True)
    records = populate(state)
    path = state / DB
    old = read_vault_key(state)
    key = state / RECOVERY
    before_backup = command(binary, "backup", "--database", path)
    archive = state / "backups" / before_backup["backup"]
    unchanged = {
        name: (state / name).read_bytes() for name in ("session-key", PERSONAL, RECOVERY, "rust-preview-v1")
    }
    rejected(binary, root, state)
    for version in (0, 2, 2**31):
        rotate(binary, path, version, ok=False)
    for batch in ("0", "1001"):
        rotate(binary, path, 1, "--batch-size", batch, ok=False)
    rotate(binary, state / PERSONAL, 1, ok=False)
    with instance_locks(path):
        rotate(binary, path, 1, ok=False)
    check(not history(state) and not (state / PENDING).exists(), "premature rotation")
    rotate(binary, path, 1, "--batch-size", "1", "--one-batch", remaining=2)
    status = compare(binary, path)
    check(status["pendingVersion"] == 2 and status["remaining"] == 2, "wrong pending state")
    check(time() + 86000 < status["decryptUntil"] <= time() + 86400, "wrong migration window")
    command(binary, "backup", "--database", path, ok=False)
    pending = state / PENDING
    check(pending.stat().st_mode & 0o777 == 0o600 and pending.stat().st_nlink == 1, "unsafe candidate")
    correct = pending.read_bytes()
    check(len(correct) == 32 and correct != old and correct not in unchanged.values(), "candidate reused")
    pending.write_bytes(secrets.token_bytes(32))
    rotate(binary, path, 1, "--renew-window", ok=False)
    pending.write_bytes(correct)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE vault_manifest SET decrypt_until=0")
        db.execute("""CREATE TRIGGER fixture_crash BEFORE INSERT ON audit WHEN NEW.action='vault.rotate.finish'
                      BEGIN SELECT RAISE(ABORT,'private-fixture'); END""")
    rotate(binary, path, 1, ok=False)
    rotate(binary, path, 1, "--renew-window", "--batch-size", "1", ok=False)
    check(not pending.exists() and read_vault_key(state) == correct, "expected interrupted switch")
    status = compare(binary, path)
    check(status["pendingVersion"] == 2 and not status["remaining"], "lost recoverable state")
    rotate(binary, path, 1, "--renew-window", ok=False)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER fixture_crash")
    rotate(binary, path, 1)
    before = path.read_bytes()
    rotate(binary, path, 1)
    check(path.read_bytes() == before, "retry rewrote credentials")
    check(
        history(state) == ["vault.rotate.begin", "vault.rotate.extend", "vault.rotate.finish"],
        "audit sequence",
    )
    readable(state, records, old)

    # Resume a Python-initiated rotation in Rust, then let Python finish one
    # initiated by Rust. Both directions must preserve the same binding and IDs.
    result = rotate_vault(path, 2, batch_size=2, one_batch=True)
    check(result == {"version": 2, "remaining": 1, "complete": False}, "reference batch")
    rotate(binary, path, 2)
    readable(state, records, correct)
    third = read_vault_key(state)
    rotate(binary, path, 3, "--batch-size", "1", "--one-batch", remaining=2)
    check(rotate_vault(path, 3)["complete"], "reference resume")
    readable(state, records, third)
    check(compare(binary, path)["vaultVersion"] == 4, "version after cross-runtime rotation")
    check(
        all((state / name).read_bytes() == data for name, data in unchanged.items()),
        "unrelated state changed",
    )
    after = command(binary, "backup", "--database", path)
    for backup in (archive, state / "backups" / after["backup"]):
        check(verify_backup(backup, key) == SCHEMA_VERSION, "backup no longer recoverable")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    with isolated() as root:
        exercise(parser.parse_args().binary.resolve(strict=True), root)
    print("F24-117..120 offline vault rotation, interruption and interoperability checks passed")
