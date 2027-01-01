"""F24-047/048. Revoke disposable browser authority and preserve operation history."""

import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3

from codex_rc.recovery import reconcile
from codex_rc.server.backup import backup_state, verify_backup
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import StateRepository
from codex_rc.server.vault import CredentialVault
from test_rust_backup_keys import DB, ENVELOPE, MANIFEST, RECOVERY
from test_rust_key_status import check, isolated
from test_rust_online_backup import inventory
from test_rust_prepare_upgrade import fixture
from test_rust_stage_restore import check_target, inspect, stage


def authority(source):
    repo = fixture(source, 24)
    CredentialVault(TargetRegistry(repo), (source / "vault-key").read_bytes())
    with repo.db(write=True) as db:
        db.executescript(
            """INSERT INTO central_push_subscriptions
                  SELECT id,user_id,'fixture-endpoint','{}' FROM devices;
               INSERT INTO account_tickets
                  SELECT 'ticket','recovery',username,id,id,'fixture-digest',1 FROM users;
               INSERT INTO account_recovery SELECT id,'proof','prompt','answer' FROM users;
               INSERT INTO approved_bindings
                  SELECT 'binding',workspace_id,user_id,'fixture','127.0.0.1',22,'fixture',
                         '/fixture/control','synthetic',1,target_id,1 FROM target_grants;
               INSERT INTO target_credentials
                  SELECT target_id,'binding',workspace_id,user_id,1,'public_only','public',NULL,NULL,1,1
                  FROM target_grants;
               INSERT INTO candidate_credentials SELECT target_id,'draft',2,'fixture',X'00',X'01',1
                  FROM target_grants;
               INSERT INTO native_interaction_claims VALUES('fixture','central','receipt',1);
               INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,
                  action,fingerprint,state,created_at,updated_at,account_scope,actor_device,origin_epoch,executor_id)
                  SELECT target_id,workspace_id,user_id,'id-'||state,'thread',
                         CASE WHEN state='awaiting_confirmation' THEN 'interaction' ELSE 'archive' END,
                         'fixture',state,1,2,'account','device','epoch','executor'
                    FROM target_grants CROSS JOIN (SELECT 'confirmed' AS state UNION ALL SELECT 'rejected'
                      UNION ALL SELECT 'unknown' UNION ALL SELECT 'submitting' UNION ALL SELECT 'awaiting_confirmation');"""
        )
    return repo


def operations(db):
    return {
        row[0]: tuple(row[1:])
        for row in db.execute(
            """SELECT operation_id,state,updated_at,target_id,workspace_id,user_id,thread_id,
                      action,fingerprint,account_scope,actor_device,origin_epoch,executor_id
               FROM central_operations"""
        )
    }


def check_cleanup(binary, root):
    source = root / "authority"
    repo = authority(source)
    original = (source / DB).read_bytes()
    archive = backup_state(source)
    with repo.db() as db:
        before = operations(db)
    for upgrade in (False, True):
        target = root / ("upgraded" if upgrade else "restored")
        report = stage(binary, archive, target, *(["--upgrade"] if upgrade else []))
        check(report["authorization"] == "isolated", "incorrect authorization result")
        check_target(binary, target, 25 if upgrade else 24)
        with StateRepository.inspect(target / DB) as db:
            for table in (
                "web_sessions",
                "central_push_subscriptions",
                "candidate_credentials",
                "account_tickets",
                "account_recovery",
            ):
                check(not db.execute(f"SELECT 1 FROM {table}").fetchall(), "old browser authority retained")
            devices = db.execute(
                """SELECT id FROM devices WHERE revoked_at IS NOT NULL AND EXISTS
                      (SELECT 1 FROM revocations WHERE kind='device' AND object_id=devices.id)"""
            ).fetchall()
            check(len(devices) == 1, "device revocation not recorded")
            for table in (
                "target_credentials",
                "target_grants",
                "approved_bindings",
                "native_interaction_claims",
            ):
                check(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 1, "authority lost")
            after = operations(db)
            check(before.keys() == after.keys(), "mutated operation identity")
            for key, row in before.items():
                if row[0] in ("submitting", "awaiting_confirmation"):
                    check(after[key][0] == "unknown" and after[key][1] > row[1], "unresolved outcome")
                    check(after[key][2:] == row[2:], "changed operation scope")
                else:
                    check(after[key] == row, "changed historical outcome")
        comparison = reconcile(target, source / DB, apply=False)
        check(not comparison["conflicts"] and not any(comparison["changes"].values()), "preview differs")
    check(original == (source / DB).read_bytes(), "source changed")
    check(repo.identity("synthetic-device") is not None, "source login removed")
    check(verify_backup(archive, source / RECOVERY) == 24, "original backup damaged")


def check_failures(binary, root):
    source = root / "failure"
    fixture(source, 21)
    archive = backup_state(source)
    target = root / "never-published"
    unrelated = root / ".restore-unrelated"
    unrelated.mkdir(mode=0o700)
    wrong = source / "other-key"
    wrong.write_bytes(os.urandom(32))
    wrong.chmod(0o600)
    before = set(root.iterdir())
    stage(binary, archive, target, "--recovery-key", wrong, ok=False)
    key = source / RECOVERY
    key.chmod(0o640)
    stage(binary, archive, target, ok=False)
    key.chmod(0o600)
    for name in (MANIFEST, ENVELOPE, DB):
        path = archive / name
        data = path.read_bytes()
        path.write_bytes(data + b"changed")
        stage(binary, archive, target, "--upgrade", ok=False)
        path.write_bytes(data)
    check(set(root.iterdir()) == before, "failed restore left a stage or deleted a sibling")
    check(verify_backup(archive, key) == 21, "backup cannot be retried")
    # A valid envelope can still carry an unrecognized trigger. Reject the
    # private copy before running revocation SQL and discard only that stage.
    with closing(sqlite3.connect(source / DB)) as db:
        db.executescript(
            """CREATE TRIGGER unexpected BEFORE DELETE ON web_sessions
               BEGIN SELECT RAISE(IGNORE); END;"""
        )
    unsupported = backup_state(source)
    for flags in (("--upgrade",), ("--upgrade", "--dry-run")):
        stage(binary, unsupported, target, *flags, ok=False)
        check(set(root.iterdir()) == before, "untrusted migration published or removed a sibling")
    inspect(binary, source, ok=False)
    checkpoint = root / "inspection"
    checkpoint.mkdir(mode=0o700)
    database = checkpoint / DB
    database.touch(mode=0o600)
    with closing(sqlite3.connect(database)) as db:
        StateRepository.upgrade(db, 21, allow_upgrade=True)
        db.executescript(
            """CREATE TABLE restore_checkpoint(id INTEGER,checkpoint TEXT,state TEXT);
               INSERT INTO restore_checkpoint VALUES(1,'fixture','released');"""
        )
    before = inventory(checkpoint)
    check(inspect(binary, checkpoint) == {"authorization": "released"}, "release status")
    check(before == inventory(checkpoint), "inspection wrote files")
    with closing(sqlite3.connect(database)) as db:
        db.execute("UPDATE restore_checkpoint SET state='malformed'")
        db.commit()
    inspect(binary, checkpoint, ok=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with isolated() as root:
        check_cleanup(binary, root)
        check_failures(binary, root)
    print("F24-047/048 recovery revocation and operation preservation checks passed")
