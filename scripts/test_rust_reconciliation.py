"""F24-142. Compare prepare-upgrade authorization previews with Python recovery."""

import argparse
from pathlib import Path
from time import time

from codex_rc.recovery import inspect_restore, reconcile
from codex_rc.server.backup import stage_restore
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from test_rust_key_status import check, command, isolated


def source_fixture(directory, version):
    initialize_private_directory(directory)
    repo = StateRepository(directory / "central.sqlite3")
    admin = repo.bootstrap_admin("fixture-admin", "private-fixture")
    member = repo.create_user("fixture-member", "private-fixture")
    with repo.db(write=True) as db:
        repo.upgrade(db, version, allow_upgrade=True)
    repo.issue(admin["id"], "private-fixture", "synthetic-device", time() + 900)
    target = repo.add_placeholder(member["id"], "Fixture")
    with repo.db(write=True) as db:
        db.execute(
            """INSERT INTO central_operations
               (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,
                state,created_at,updated_at,actor_device,account_scope,origin_epoch)
               SELECT target_id,workspace_id,user_id,'op','thread','archive','fixture',
                      'unknown',1,2,'device','scope','epoch' FROM target_grants"""
        )
        db.execute("INSERT INTO native_interaction_claims VALUES ('claim','central','op',1)")
        db.executemany(
            "INSERT INTO connection_attempts VALUES (?,?,1,NULL,NULL)", [(target, "z"), (target, "a")]
        )
        if version >= 22:
            db.execute("UPDATE central_operations SET executor_id='executor'")
            db.execute(
                """INSERT INTO central_batches SELECT target_id,'batch',workspace_id,user_id,
                     'device','scope','epoch','executor','archive','fixture',1,1 FROM target_grants"""
            )
            db.execute(
                """INSERT INTO central_batch_members
                   VALUES (?,'batch',0,'skipped-thread','skipped-op','fixture','skipped',1)""",
                (target,),
            )
        if version >= 23:
            db.execute(
                """INSERT INTO target_recovery(workspace_id,user_id,target_id,policy,revision,start_claimed)
                   SELECT workspace_id,user_id,target_id,'enabled',2,1 FROM target_grants"""
            )
    return repo


def reference(staged, database):
    files = (database, staged / database.name)
    before = [path.read_bytes() for path in files]
    report = reconcile(staged, database, apply=False)
    check(before == [path.read_bytes() for path in files], "preview changed a database")
    check(inspect_restore(staged) == {"authorization": "isolated"}, "checkpoint was released")
    return report


def exercise(binary, root):
    for version in range(21, 25):
        source = root / f"source-{version}"
        staged = root / f"staged-{version}"
        repo = source_fixture(source, version)
        before = repo.path.read_bytes()
        result = command(binary, "prepare-upgrade", "--data-dir", source, "--restore-dir", staged)
        check(repo.path.read_bytes() == before, "upgrade changed the original database")
        expected = reference(staged, repo.path)
        (archive,) = (source / "backups").iterdir()
        expected.update(
            sourceSchema=version, schema=SCHEMA_VERSION, backup=archive.name, personalCopied=False
        )
        check(result == expected, "authorization report differs from Python")
        check(not expected["conflicts"] and not any(expected["changes"].values()), "unexpected difference")
        with StateRepository.inspect(repo.path) as db:
            check(db.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 1, "source device lost")
        with StateRepository.inspect(staged / repo.path.name) as db:
            check(not db.execute("SELECT 1 FROM web_sessions").fetchone(), "live device")
            check(not db.execute("SELECT 1 FROM devices WHERE revoked_at IS NULL").fetchone(), "live login")

    # A disabled member still has a grant in this synthetic pre-upgrade image.
    # The staged account is already disabled, but that grant must still be removed.
    source, staged = root / "blocked", root / "unpublished"
    repo = source_fixture(source, 24)
    with repo.db(write=True) as db:
        db.execute("UPDATE users SET enabled=0 WHERE platform_role='user'")
    original = repo.path.read_bytes()
    command(binary, "prepare-upgrade", "--data-dir", source, "--restore-dir", staged, ok=False)
    check(not staged.exists() and repo.path.read_bytes() == original, "published or mutated on revocation")
    (archive,) = (source / "backups").iterdir()
    restored = root / "reference"
    stage_restore(archive, restored, source / "backup-key", upgrade_schema=True)
    expected = reference(restored, repo.path)
    check(not expected["conflicts"], "unexpected history conflict")
    check(
        expected["changes"]["removedGrants"] == 1 and sum(expected["changes"].values()) == 1,
        "expected exactly one stale grant",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    with isolated() as root:
        exercise(parser.parse_args().binary.resolve(strict=True), root)
    print("F24-142 authorization previews match Python and refuse stale grants")
