"""The explicit one-command preparation never switches a live installation."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from time import time
from unittest.mock import patch

import asyncssh

from codex_rc import portable
from codex_rc.instance import instance_locks
from codex_rc.recovery import inspect_restore, reconcile, require_released
from codex_rc.server.backup import backup_state, inspect_database, stage_restore, verify_backup
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.personal import personal_db
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.vault import CredentialVault, initialize_vault_key


class OfflineUpgradeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.source = root / "before"
        self.destination = root / "after"
        initialize_private_directory(self.source)
        self.database = self.source / "central.sqlite3"
        self.repo = StateRepository(self.database)
        self.admin = self.repo.bootstrap_admin("fixture-admin", "synthetic-hash")
        self.key = initialize_vault_key(TargetRegistry(self.repo), self.source)
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, 24, allow_upgrade=True)
        self.repo.add_placeholder(self.admin["id"], "Fixture", "ssh")
        self.paths = ["--data-dir", str(self.source), "--restore-dir", str(self.destination)]
        self.personal = self.source / "central.sqlite3.personal.sqlite3"

    def prepare(self, expected=0, paths=None):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(
                portable.main(["prepare-upgrade", *(paths or self.paths)]), expected, err.getvalue()
            )
        if expected:
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
            return
        return json.loads(out.getvalue())

    def test_staged_copy_preserves_wal_and_requires_explicit_release(self):
        self.repo.issue(self.admin["id"], "synthetic-hash", "synthetic-device", time() + 900)
        original = self.database.read_bytes()
        with personal_db(self.database) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("INSERT INTO appearance VALUES ('fixture','example','{}')")
            db.commit()
            self.assertTrue(Path(str(self.personal) + "-wal").stat().st_size)
            result = self.prepare()
        self.assertTrue(result["personalCopied"])
        self.assertEqual((result["sourceSchema"], result["schema"]), (24, SCHEMA_VERSION))
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(
            verify_backup(self.source / "backups" / result["backup"], self.source / "backup-key"), 24
        )
        self.assertEqual(inspect_restore(self.destination)["authorization"], "isolated")
        staged = self.destination / self.database.name
        self.assertEqual(inspect_database(staged), (SCHEMA_VERSION, True))
        with self.assertRaisesRegex(ValueError, "isolated"):
            require_released(staged)
        self.assertIsNone(StateRepository(staged).identity("synthetic-device"))
        self.assertIsNotNone(self.repo.identity("synthetic-device"))
        copied = self.destination / self.personal.name
        self.assertEqual(copied.stat().st_mode & 0o777, 0o600)
        with closing(sqlite3.connect(copied)) as db:
            self.assertEqual(db.execute("SELECT data FROM appearance").fetchall(), [("{}",)])
        self.prepare(1)
        with redirect_stdout(StringIO()):
            self.assertEqual(portable.main(["reconcile-restore", *self.paths, "--apply"]), 0)
        require_released(staged)
        self.assertEqual(original, self.database.read_bytes())

    def legacy_verified_password(self):
        registry = TargetRegistry(self.repo)
        self.repo.issue(self.admin["id"], "synthetic-hash", "fixture", time() + 900)
        owner = self.repo.identity("fixture")
        key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        binding = ApprovedSSHBinding("192.0.2.10", 22, "alpha", "/fixture/alpha.sock", key)
        target = registry.claim(owner, registry.approve(owner.user_id, "Alpha", binding))
        vault = CredentialVault(registry, self.key)
        with self.repo.db(write=True) as db:
            saved = vault.prepare_password(db, owner, target, "synthetic")
            vault.commit_password(db, owner, target, saved)
            db.execute(
                "INSERT INTO connection_attempts VALUES (?, 'initial', ?, ?, NULL)", (target, time(), time())
            )
        return target, vault, saved

    def test_only_upgrade_gates_a_legacy_verified_password_without_account_proof(self):
        target, vault, saved = self.legacy_verified_password()
        baseline = self.database.read_bytes()
        self.prepare()
        with redirect_stdout(StringIO()):
            self.assertEqual(portable.main(["reconcile-restore", *self.paths, "--apply"]), 0)
        self.assertEqual(baseline, self.database.read_bytes())
        staged = StateRepository(self.destination / self.database.name)
        staged.issue(self.admin["id"], "synthetic-hash", "new", time() + 900)
        current = staged.identity("new")
        with staged.db() as db:
            with self.assertRaises(PermissionError):
                TargetRegistry(staged).require_saved_restore(db, current, target)
            TargetRegistry(staged).require_saved_restore(db, current, target, mode="explicit")
            self.assertEqual(vault.password_info(db, target)["revision"], saved.revision)
        # A current-schema backup of an ordinary database remains unchanged.
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
        snapshot = backup_state(self.source)
        ordinary = self.source.parent / "restored"
        stage_restore(snapshot, ordinary, self.source / "backup-key", upgrade_schema=True)
        restored = StateRepository(ordinary / self.database.name)
        with restored.db() as db:
            self.assertFalse(
                db.execute("SELECT 1 FROM sqlite_master WHERE name='restore_connection_checks'").fetchone()
            )
        self.assertEqual(reconcile(ordinary, self.database, apply=True)["authorization"], "released")

    def test_upgrade_rejects_lost_verification_check_before_release(self):
        self.legacy_verified_password()
        baseline = self.database.read_bytes()
        self.prepare()
        staged = StateRepository(self.destination / self.database.name)
        for change in ("DELETE FROM restore_connection_checks", "DROP TABLE restore_connection_checks"):
            with self.subTest(change=change):
                with staged.db(write=True) as db:
                    db.execute(change)
                for apply in (False, True):
                    report = reconcile(self.destination, self.database, apply=apply)
                    self.assertEqual(report["conflicts"], ["restore_connection_checks"])
                    self.assertEqual(report["authorization"], "isolated")
                with self.assertRaisesRegex(ValueError, "isolated"):
                    require_released(staged.path)
        self.assertEqual(self.database.read_bytes(), baseline)

    def test_same_schema_restore_compares_existing_checks_without_regenerating_them(self):
        self.legacy_verified_password()
        self.prepare()
        self.assertEqual(reconcile(self.destination, self.database, apply=True)["authorization"], "released")
        current = self.destination / self.database.name
        copy = self.source.parent / "same-version"
        stage_restore(
            backup_state(self.destination), copy, self.destination / "backup-key", upgrade_schema=True
        )
        self.assertEqual(reconcile(copy, current)["conflicts"], [])
        with StateRepository(copy / self.database.name).db(write=True) as db:
            self.assertEqual(db.execute("DELETE FROM restore_connection_checks").rowcount, 1)
        report = reconcile(copy, current, apply=True)
        self.assertEqual(report["conflicts"], ["restore_connection_checks"])
        self.assertEqual(report["authorization"], "isolated")

    def test_live_and_unsafe_paths_rejected_before_backup(self):
        with instance_locks(self.database):
            self.prepare(1)
        for path in (self.source, self.source / "nested", Path("relative")):
            self.prepare(1, [*self.paths[:-1], str(path)])
        self.destination.symlink_to(self.source.parent / "missing")
        self.prepare(1)
        self.assertTrue(self.destination.is_symlink())
        self.assertFalse((self.source / "backups").exists())

    def test_rejects_unfinished_operation(self):
        with self.repo.db(write=True) as db:
            db.execute(
                """INSERT INTO central_operations
                (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,
                updated_at,account_scope,actor_device,origin_epoch)
                SELECT id,workspace_id,?,'in-flight','thread','settings','fixture','submitting',
                1,2,'account','device','epoch' FROM targets""",
                (self.admin["id"],),
            )
        self.prepare(1)
        self.assertFalse(self.destination.exists())

    def test_failed_personal_copy_or_reconciliation_never_publishes(self):
        self.personal.symlink_to(self.database)
        self.prepare(1)
        self.assertFalse(self.destination.exists())
        self.personal.unlink()
        with patch(
            "codex_rc.offline_upgrade.reconcile",
            return_value={"authorization": "isolated", "conflicts": ["fixture"], "changes": {}},
        ):
            self.prepare(1)
        self.assertFalse(self.destination.exists())
        self.assertEqual(inspect_database(self.database)[0], 24)
        self.assertFalse(self.prepare()["personalCopied"])

    def test_prior_schemas_without_personal_state(self):
        for version in (21, 22, 23):
            with self.subTest(schema=version):
                source = self.source.parent / f"schema-{version}"
                destination = self.source.parent / f"staged-{version}"
                initialize_private_directory(source)
                database = source / "central.sqlite3"
                repo = StateRepository(database)
                repo.bootstrap_admin("fixture-admin", "synthetic-hash")
                with repo.db(write=True) as db:
                    repo.upgrade(db, version, allow_upgrade=True)
                result = self.prepare(paths=["--data-dir", str(source), "--restore-dir", str(destination)])
                self.assertEqual(result["sourceSchema"], version)
                self.assertEqual(result["authorization"], "isolated")
                self.assertFalse(result["personalCopied"])
                self.assertEqual(inspect_database(database)[0], version)
                self.assertEqual(inspect_database(destination / database.name)[0], SCHEMA_VERSION)

    def test_current_schema_refused(self):
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
        self.prepare(1)
        self.assertFalse(self.destination.exists())
