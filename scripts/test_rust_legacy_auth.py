"""F24-121/122/124. Compare isolated legacy copies with the Python migrations."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from time import time

import asyncssh

from codex_rc.server.backup import backup_state, stage_restore, verify_backup
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import BASE_SCHEMA_VERSION, SCHEMA_VERSION, StateRepository
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.vault import CredentialVault
from codex_rc.server.web_identity import authorized_session
from test_rust_backup_keys import DB, RECOVERY
from test_rust_key_status import check, isolated
from test_rust_online_backup import inventory
from test_rust_prepare_upgrade import fixture, prepare
from test_rust_stage_restore import check_target, pre_ledger, stage


def host_key():
    return asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()


def bindings(db):
    return {
        table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
        for table in ("approved_bindings", "targets", "target_grants", "target_credentials", "socket_claims")
    }


def indexes(db):
    return dict(
        db.execute(
            """SELECT name,sql FROM sqlite_schema WHERE type='index'
               AND name IN ('binding_endpoint','binding_host_socket')"""
        )
    )


def ambiguous_approvals(binary, root):
    source, staged, reference = root / "v3", root / "baseline", root / "reference-3"
    pre_ledger(source, 3)
    first, second, third = host_key(), host_key(), host_key()
    with closing(sqlite3.connect(source / DB)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("INSERT INTO users VALUES ('other','second','fixture','user',1,1)")
        db.execute("INSERT INTO workspaces VALUES ('second','other','fixture')")
        db.execute("INSERT INTO memberships VALUES ('second','other','owner')")
        for name, user, address, port, path, key, enabled in (
            ("first", "owner", "192.0.2.1", 22, "/sock", first, 1),
            ("second", "other", "192.0.2.1", 22, "/sock", second, 1),
            ("alias", "owner", "192.0.2.2", 23, "/sock", second, 1),
            ("pending", "other", "192.0.2.3", 22, "/sock", first, 1),
            ("safe", "owner", "192.0.2.1", 23, "/sock", third, 1),
            ("prior", "other", "192.0.2.1", 23, "/sock", third, 0),
            ("distinct", "other", "192.0.2.1", 22, "/elsewhere", first, 1),
        ):
            workspace = "workspace" if user == "owner" else "second"
            target = name if name not in ("pending", "prior") else None
            if target:
                db.execute(
                    "INSERT INTO targets VALUES (?,?,'fixture','ssh','unconfigured',1)", (target, workspace)
                )
                db.execute("INSERT INTO target_grants VALUES (?,?,?,'owner')", (workspace, target, user))
            db.execute(
                "INSERT INTO approved_bindings VALUES (?,?,?,'fixture',?,?,'linux',?,?,?,?,1)",
                (name, workspace, user, address, port, path, f"{key} {name}", enabled, target),
            )

    original = (source / DB).read_bytes()
    denied = root / "not-an-upgrade"
    prepare(binary, source, denied, ok=False)
    check(not denied.exists() and not (source / "backups").exists(), "prepared a pre-ledger source")
    archive = backup_state(source)
    stage(binary, archive, denied, "--upgrade", ok=False)
    check(not denied.exists(), "upgraded a pre-ledger backup")
    stage_restore(archive, reference, source / RECOVERY)
    report = stage(binary, archive, staged, "--recovery-key", source / RECOVERY)
    check(report["sourceSchema"] == 3 and report["schema"] == BASE_SCHEMA_VERSION, "wrong baseline")
    check_target(binary, staged, BASE_SCHEMA_VERSION)
    with StateRepository.inspect(staged / DB) as actual, StateRepository.inspect(reference / DB) as expected:
        check(bindings(actual) == bindings(expected), "v3 binding or target differs from Python")
        check(len(indexes(actual)) == 2 and indexes(actual) == indexes(expected), "global index mismatch")
        active = {row[0] for row in actual.execute("SELECT id FROM approved_bindings WHERE enabled=1")}
        disabled = {row[0] for row in actual.execute("SELECT id FROM targets WHERE status='disabled'")}
        check(active == {"safe", "distinct"}, "ambiguous approval retained or safe approval disabled")
        check(disabled == {"first", "second", "alias"}, "wrong targets disabled")
    check(original == (source / DB).read_bytes(), "v3 source changed")
    check(verify_backup(archive, source / RECOVERY) == 3, "v3 archive damaged")


def old_logins(source, version):
    repo = fixture(source, version)
    owner = repo.identity("synthetic-device")
    other = repo.create_user("other", "fixture")
    repo.issue(other["id"], "fixture", "other-login", time() + 900)
    registry = TargetRegistry(repo)
    vault = CredentialVault(registry, (source / "vault-key").read_bytes())
    binding = ApprovedSSHBinding("192.0.2.20", 22, "linux", "/fixture/socket", host_key())
    approval = registry.approve(owner.user_id, "fixture", binding)
    target = registry.claim(owner, approval)
    vault.generate(owner, target, 0)
    with repo.db(write=True) as db:
        db.execute("INSERT INTO socket_claims VALUES ('private',?)", (approval,))
        db.execute("INSERT INTO devices(id,user_id,created_at) VALUES ('idle',?,1)", (owner.user_id,))
        db.execute(
            "INSERT INTO devices(id,user_id,created_at,revoked_at) VALUES ('old',?,1,42)", (owner.user_id,)
        )
        db.execute("INSERT INTO revocations VALUES ('device','old',42)")
        db.execute("INSERT INTO web_sessions VALUES ('expired',?,'old',1,2)", (owner.user_id,))
        db.execute(
            "INSERT INTO central_push_subscriptions VALUES (?,?,'fixture','{}')",
            (owner.device_id, owner.user_id),
        )
        if version == 24:
            db.execute("INSERT INTO browser_logins VALUES ('existing',?,'version',7)", (owner.device_id,))
    return owner, repo.identity("other-login")


def unique(db, sql, expected=sqlite3.SQLITE_CONSTRAINT_UNIQUE):
    try:
        db.execute(sql)
    except sqlite3.IntegrityError as error:
        check(error.sqlite_errorcode == expected, "unexpected constraint failure")
    else:
        raise AssertionError("conflicting binding accepted")


def exercise_indexes(staged, other):
    # Test insertions exclusively in memory. Leave the private stage isolated.
    with StateRepository.inspect(staged / DB) as original, closing(sqlite3.connect(":memory:")) as db:
        original.backup(db)
        db.execute("PRAGMA foreign_keys=ON")
        unique(
            db,
            """INSERT INTO approved_bindings SELECT 'endpoint',workspace_id,user_id,label,address,port,
               'another',socket_path,'different',1,NULL,1 FROM approved_bindings""",
        )
        unique(
            db,
            """INSERT INTO approved_bindings SELECT 'alias',workspace_id,user_id,label,'192.0.2.33',2222,
               linux_user,socket_path,host_key||' comment',1,NULL,1 FROM approved_bindings""",
        )
        db.execute(
            """INSERT INTO approved_bindings SELECT 'independent',?,?,label,address,port,linux_user,
               socket_path,host_key,1,NULL,1 FROM approved_bindings""",
            (other.workspace_id, other.user_id),
        )
        unique(
            db,
            "INSERT INTO socket_claims VALUES ('private','independent')",
            sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY,
        )
        for table in ("target_grants", "target_credentials"):
            rows = db.execute(f"SELECT 1 FROM {table} WHERE user_id=?", (other.user_id,)).fetchall()
            check(not rows, "cross-owner registration granted access")


def browser_and_indexes(binary, root, version):
    source, staged, reference = root / f"v{version}", root / f"v{version}-copy", root / f"ref-{version}"
    owner, other = old_logins(source, version)
    original = (source / DB).read_bytes()
    report = prepare(binary, source, staged)
    check(report["sourceSchema"] == version and report["schema"] == SCHEMA_VERSION, "upgrade versions")
    check(not report["conflicts"] and not any(report["changes"].values()), "authorization changed")
    check_target(binary, staged, SCHEMA_VERSION)
    archive = source / "backups" / report["backup"]
    before = inventory(archive)
    stage_restore(archive, reference, source / RECOVERY, upgrade_schema=True)
    with (
        StateRepository.inspect(source / DB) as old,
        StateRepository.inspect(staged / DB) as actual,
        StateRepository.inspect(reference / DB) as expected,
    ):
        check(bindings(old) == bindings(actual) == bindings(expected), "approval or credential data changed")
        check(len(indexes(actual)) == 2 and indexes(actual) == indexes(expected), "owner index mismatch")
        check(indexes(old) != indexes(actual), "old global indexes retained")
        for identity in (owner, other):
            check(authorized_session(old, identity), "original login invalidated")
            check(not authorized_session(actual, identity), "old login usable in upgraded copy")
        for table in ("web_sessions", "central_push_subscriptions"):
            check(not actual.execute(f"SELECT 1 FROM {table}").fetchall(), "old browser authority retained")
        for db in (actual, expected):
            devices = dict(db.execute("SELECT id,revoked_at FROM devices"))
            ledger = dict(db.execute("SELECT object_id,revoked FROM revocations WHERE kind='device'"))
            check(len(devices) == 4 and all(devices.values()), "not all devices revoked")
            check(
                devices.keys() == ledger.keys() and ledger["old"] == devices["old"] == 42, "lost revocation"
            )
            rows = db.execute("SELECT browser,device_id,version,changed FROM browser_logins").fetchall()
            prior = [("existing", owner.device_id, "version", 7)] if version == 24 else []
            check([tuple(row) for row in rows] == prior, "browser ownership inferred or overwritten")
    exercise_indexes(staged, other)
    check(
        inventory(archive) == before and verify_backup(archive, source / RECOVERY) == version,
        "archive changed",
    )
    check(original == (source / DB).read_bytes(), "source changed")


def wrong_index(binary, root):
    source, denied = root / "wrong-index", root / "never-published"
    repo = fixture(source, 24)
    with repo.db(write=True) as db:
        db.execute("DROP INDEX binding_host_socket")
        db.execute(
            "CREATE UNIQUE INDEX binding_host_socket ON approved_bindings(host_key,socket_path) WHERE enabled=1"
        )
    original = (source / DB).read_bytes()
    prepare(binary, source, denied, ok=False)
    check(not denied.exists() and not (source / "backups").exists(), "untrusted schema backed up")
    archive = backup_state(source)
    stage(binary, archive, denied, "--upgrade", ok=False)
    check(not denied.exists() and original == (source / DB).read_bytes(), "untrusted schema accepted")


def run(binary, root):
    ambiguous_approvals(binary, root)
    for version in (23, 24):
        browser_and_indexes(binary, root, version)
    wrong_index(binary, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with isolated() as root:
        run(binary, root)
    print("F24-121/122/124 isolated legacy authorization checks passed")
