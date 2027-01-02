"""F24-052..055/123. Stopped, disposable recovery pairs only."""

import argparse
from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess

from codex_rc.instance import instance_locks
from codex_rc.recovery import inspect_restore, reconcile
from codex_rc.server.backup import backup_state, stage_restore
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import StateRepository
from codex_rc.server.vault import CredentialVault, initialize_vault_key
from test_rust_admin_cli import INIT, USER, invoke
from test_rust_backup_keys import DB, PERSONAL, RECOVERY
from test_rust_key_status import check, isolated
from test_rust_online_backup import MARKER, backup, fingerprint
from test_rust_prepare_upgrade import fixture
from test_rust_stage_restore import stage


def call(binary, source, target, *, apply=False, error=False):
    args = [binary, "reconcile-restore", "--data-dir", source, "--restore-dir", target]
    if apply:
        args.append("--apply")
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=30, umask=0o077)
    output = result.stdout + result.stderr
    for fragment in (b"private-fixture", b"synthetic-hash", os.fsencode(source), os.fsencode(target)):
        check(fragment not in output, "private recovery information disclosed")
    if error:
        check(result.returncode == 1 and not result.stdout and result.stderr, "unsafe pair accepted")
        return None
    check(result.stdout and not result.stderr, "reconciliation report missing")
    report = json.loads(result.stdout)
    check(result.returncode == int(bool(report["conflicts"])), "incorrect conflict status")
    return report


def inventory(path):
    return {p.name: (p.stat().st_mtime_ns, fingerprint(p)) for p in path.iterdir() if p.is_file()}


def pair(binary, root, name, version=24, *, native=False, upgrade=False):
    source = root / (name + "-current")
    target = root / (name + "-recovery")
    if native:
        invoke(binary, [INIT, "--data-dir", source], prompts=[(USER, "fixture")], policy="random", ok=True)
        repo = StateRepository(source / DB)
    else:
        repo = fixture(source, version)
    registry = TargetRegistry(repo)
    CredentialVault(registry, initialize_vault_key(registry, source))
    user = repo.create_user("member", "fixture")["id"]
    departed = repo.create_user("departing", "fixture")["id"]
    target_id = repo.add_placeholder(user, "Synthetic SSH", "ssh")
    with repo.db(write=True) as db:
        db.execute("UPDATE targets SET config_revision=17 WHERE id=?", (target_id,))
        db.execute(
            """INSERT INTO approved_bindings
               SELECT 'binding',workspace_id,user_id,'fixture','127.0.0.1',22,'fixture',
                      '/fixture/control','synthetic',1,target_id,1 FROM target_grants WHERE target_id=?""",
            (target_id,),
        )
        db.execute("INSERT INTO socket_claims VALUES('claim','binding')")
        db.execute(
            """INSERT INTO target_credentials SELECT target_id,id,workspace_id,user_id,3,
                      'public_only','public',NULL,NULL,1,1 FROM approved_bindings"""
        )
        db.execute(
            """INSERT INTO target_passwords SELECT target_id,id,workspace_id,user_id,
                      'version-3',X'00',X'01',1,1 FROM approved_bindings"""
        )
        db.execute(
            """INSERT INTO environment_requests SELECT 'pending',id,owner_id,'fixture',
                      '127.0.0.1',22,'fixture','/fixture/request',1 FROM workspaces WHERE owner_id=?""",
            (user,),
        )
        db.execute(
            """INSERT INTO environment_requests SELECT 'edited',id,owner_id,'fixture',
                      '127.0.0.1',22,'fixture','/fixture/other',1 FROM workspaces
                      WHERE owner_id=(SELECT id FROM users WHERE platform_role='admin')"""
        )
        db.execute("INSERT INTO revocations VALUES('device','first',100.125),('device','second',200.5)")
    if native:
        archive = backup(binary, source)
        stage(binary, archive, target)
    else:
        archive = backup_state(source)
        stage_restore(archive, target, source / RECOVERY, upgrade_schema=upgrade)
    return source, target, repo, user, departed


def revoke(binary, root, name, version, *, native=False, upgrade=False):
    source, target, repo, user, departed = pair(binary, root, name, version, native=native, upgrade=upgrade)
    before = inventory(source), inventory(target)
    original = call(binary, source, target)
    check(original == reconcile(target, source / DB, apply=False), "initial preview")
    check(before == (inventory(source), inventory(target)), "preview wrote state")
    repo.set_enabled(user, False)
    with repo.db(write=True) as db:
        db.execute("UPDATE users SET enabled=0,departed_at=700.375 WHERE id=?", (departed,))
        db.execute("INSERT INTO revocations VALUES('departure',?,700.375)", (departed,))
        db.execute("UPDATE revocations SET revoked=150.25 WHERE object_id IN ('first','second')")
        db.execute("UPDATE environment_requests SET label='changed' WHERE id='edited'")
    preview = call(binary, source, target)
    check(preview == reconcile(target, source / DB, apply=False), "Python preview differs")
    check(
        preview["changes"]
        == dict(disabledUsers=1, departedUsers=1, disabledTargets=1, revokedBindings=1, removedGrants=1),
        "wrong authorization counts",
    )
    current = inventory(source)
    restored = inventory(target)
    check(before[1] == restored, "preview applied changes")
    report = call(binary, source, target, apply=True)
    check(report == preview | {"authorization": "released"}, "wrong release report")
    check(inspect_restore(target) == {"authorization": "released"}, "not released")
    check(inventory(source) == current, "authority changed")
    check((target / MARKER).exists() == native, "installation identity changed")
    if native:
        check(inventory(target)[PERSONAL] == restored[PERSONAL], "personal state changed")
    with StateRepository.inspect(target / DB) as db:
        check(db.execute("SELECT enabled FROM users WHERE id=?", (user,)).fetchone()[0] == 0, "enabled")
        row = db.execute("SELECT enabled,departed_at FROM users WHERE id=?", (departed,)).fetchone()
        check(tuple(row) == (0, 700.375), "lost departure time")
        row = db.execute("SELECT status,config_revision FROM targets WHERE config_revision=17").fetchone()
        check(tuple(row) == ("disabled", 17), "target retained or revision lost")
        check(not db.execute("SELECT 1 FROM approved_bindings WHERE enabled=1").fetchall(), "binding")
        for table in ("socket_claims", "target_passwords", "target_credentials", "environment_requests"):
            check(not db.execute(f"SELECT 1 FROM {table}").fetchall(), "stale authorization")
        check(not db.execute("SELECT 1 FROM target_grants WHERE user_id=?", (user,)).fetchall(), "grant")
        times = dict(db.execute("SELECT object_id,revoked FROM revocations WHERE kind='device'"))
        check(times["first"] == 150.25 and times["second"] == 200.5, "revocation watermark")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "broken references")
    remaining = reconcile(target, source / DB, apply=False)
    check(not remaining["conflicts"] and not any(remaining["changes"].values()), "remaining differences")
    call(binary, source, target, apply=True, error=True)


def conflicts(binary, root):
    source, target, repo, user, _ = pair(binary, root, "conflict", upgrade=True)
    check(not call(binary, source, target)["conflicts"], "initial history conflict")
    repo.set_enabled(user, False)
    with repo.db(write=True) as db:
        db.execute("UPDATE users SET password_hash='changed' WHERE platform_role='admin'")
        db.execute(
            """INSERT INTO connection_attempts SELECT target_id,'stop',1,NULL,'manual_disconnect'
               FROM approved_bindings"""
        )
    before = inventory(source), inventory(target)
    expected = reconcile(target, source / DB, apply=False)
    check(expected["conflicts"] == ["account_credentials_or_role", "connection_attempts"], "fixture")
    for apply in (False, True):
        check(call(binary, source, target, apply=apply) == expected, "conflict did not block release")
        check(before == (inventory(source), inventory(target)), "conflict changed state")


def refusals(binary, root):
    source, target, repo, *_ = pair(binary, root, "blocked")
    for state in (source, target):
        with instance_locks(state / DB):
            for apply in (False, True):
                call(binary, source, target, apply=apply, error=True)
        lock = state / "rust-server.lock"
        lock.touch(mode=0o600)
        with lock.open("rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            call(binary, source, target, apply=True, error=True)
    call(binary, source, source, apply=True, error=True)
    alias = root / "alias"
    alias.symlink_to(target, target_is_directory=True)
    call(binary, source, alias, apply=True, error=True)
    key = target / "session-key"
    original = key.read_bytes()
    key.write_bytes(os.urandom(32))
    call(binary, source, target, apply=True, error=True)
    key.write_bytes(original)
    with closing(sqlite3.connect(source / DB)) as db:
        db.execute("BEGIN IMMEDIATE")
        call(binary, source, target, apply=True, error=True)
        db.rollback()
    with repo.db(write=True) as db:
        db.execute(
            "UPDATE target_grants SET role='read' WHERE target_id IN (SELECT target_id FROM approved_bindings)"
        )
    before = inventory(target)
    call(binary, source, target, apply=True, error=True)
    check(inventory(target) == before, "residual difference failed to roll back")
    with closing(sqlite3.connect(target / DB)) as db:
        db.executescript(
            """CREATE TRIGGER skip_release BEFORE UPDATE ON restore_checkpoint
               BEGIN SELECT RAISE(IGNORE); END;"""
        )
    call(binary, source, target, apply=True, error=True)
    check(inspect_restore(target) == {"authorization": "isolated"}, "failed check released state")


def run(binary, root):
    revoke(binary, root, "base", 18)
    revoke(binary, root, "old", 21, upgrade=True)
    revoke(binary, root, "python", 24)
    revoke(binary, root, "native", 25, native=True)
    conflicts(binary, root)
    refusals(binary, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with isolated() as root:
        run(binary, root)
    print("F24-052/053/054/055/123 offline reconciliation checks passed")
