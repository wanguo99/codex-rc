"""Private backup/restore rehearsal and independent user-service setup."""

import fcntl
import os
import tempfile
import unittest
from pathlib import Path
from time import time
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

from fastapi import HTTPException

from codex_rc.cli import main, unit_name
from codex_rc.central.auth import CentralAuth
from codex_rc.central.budget import ReadBudget
from codex_rc.central.backup import backup_central, inspect_database, stage_restore, verify_backup
from codex_rc.central.config import initialize_private_directory
from codex_rc.central.registry import TargetRegistry
from codex_rc.central.repository import (
    CentralIdentity,
    CentralRepository,
    BASE_SCHEMA_VERSION,
    SCHEMA_VERSION,
)
from codex_rc.central.vault import CredentialVault, initialize_vault_key
from codex_rc.instance import instance_locks


class PrivateBackupTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        initialize_private_directory(self.root)
        self.repo = CentralRepository(self.root / "central.sqlite3")
        self.user = self.repo.bootstrap_admin("fixture-admin", "synthetic-hash")
        self.vault_key = initialize_vault_key(TargetRegistry(self.repo), self.root)
        CredentialVault(TargetRegistry(self.repo), self.vault_key)
        self.repo.add_placeholder(self.user["id"], "Synthetic environment", "ssh")

    def test_pending_rotation_never_publishes_a_partial_snapshot(self):
        with self.repo.db(write=True) as db:
            db.execute("UPDATE vault_manifest SET pending=active+1 WHERE id=1")
        with self.assertRaisesRegex(ValueError, "pending vault key rotation"):
            backup_central(self.root)
        self.assertFalse(list((self.root / "backups").iterdir()))
        with self.repo.db() as db:
            self.assertIsNotNone(db.execute("SELECT pending FROM vault_manifest WHERE id=1").fetchone()[0])

    def test_snapshot_and_restore_rehearsal_preserve_live_data(self):
        with self.repo.db() as before:
            count = before.execute("SELECT COUNT(*) FROM targets").fetchone()[0]
        snapshot = backup_central(self.root)
        self.assertEqual(verify_backup(snapshot, self.root / "backup-key"), BASE_SCHEMA_VERSION)
        self.assertEqual(inspect_database(snapshot / "central.sqlite3"), (BASE_SCHEMA_VERSION, True))
        self.assertEqual(snapshot.stat().st_mode & 0o777, 0o700)
        self.assertTrue(all(p.stat().st_mode & 0o077 == 0 for p in snapshot.iterdir()))
        self.assertEqual(
            {p.name for p in snapshot.iterdir()}, {"central.sqlite3", "key-envelope", "manifest.json"}
        )
        with self.repo.db() as after:
            self.assertEqual(after.execute("SELECT COUNT(*) FROM targets").fetchone()[0], count)

    def test_online_backup_preserves_legacy_instance_lock_and_profile_location(self):
        state = self.root / "other"
        initialize_private_directory(state)
        db_path = state / "central.sqlite3"
        repo = CentralRepository(db_path)
        repo.bootstrap_admin("other-fixture", "synthetic-hash")
        with repo.db(write=True) as db:
            repo.upgrade(db, SCHEMA_VERSION)
        profile = self.root / "profile.toml"
        profile.write_text('config_dir = "other"\n', encoding="utf-8")
        alias = self.root / "directory-alias"
        alias.symlink_to(state, target_is_directory=True)
        fd = os.open(state, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, "Another Codex RC instance"):
                with instance_locks(alias / db_path.name):
                    self.fail("A directory alias must contend with the original Linux lock")
            with patch.dict(os.environ, {"CODEX_RC_CENTRAL_DIR": str(state)}):
                with redirect_stdout(StringIO()):
                    self.assertEqual(main(["backup", "-c", str(profile), "--data-dir", str(state)]), 0)
            snapshot = next((state / "backups").iterdir())
            with CentralRepository.inspect(snapshot / db_path.name) as db:
                self.assertEqual(
                    tuple(db.execute("SELECT username FROM users").fetchone()), ("other-fixture",)
                )
            self.assertEqual(verify_backup(snapshot, state / "backup-key"), SCHEMA_VERSION)
            self.assertFalse((self.root / "backups").exists())
        finally:
            os.close(fd)

    def test_restore_stages_only_new_directory_and_revokes_browser_sessions(self):
        self.repo.issue(self.user["id"], "synthetic-hash", "fixture-digest", time() + 600)
        snapshot = backup_central(self.root)
        recovered = self.root / "staged-recovery"
        stage_restore(snapshot, recovered, self.root / "backup-key")
        restored = CentralRepository(recovered / "central.sqlite3")
        self.assertIsNotNone(self.repo.identity("fixture-digest"))
        self.assertIsNone(restored.identity("fixture-digest"))
        self.assertTrue(restored.has_admin())
        with self.assertRaises(FileExistsError):
            stage_restore(snapshot, recovered, self.root / "backup-key")
        self.assertTrue(restored.has_admin())

    def test_schema_upgrade_only_touches_new_isolated_copy_and_keeps_operation_ids(self):
        from codex_rc.recovery import inspect_restore, reconcile, require_released
        from codex_rc import portable

        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, 21)
            db.execute(
                """INSERT INTO central_operations
             (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at,
              account_scope,actor_device,origin_epoch)
             SELECT id,workspace_id,?,'historical-id','thread','settings','fixture','awaiting_confirmation',
             1,2,'account','device','epoch' FROM targets""",
                (self.user["id"],),
            )
        self.repo.issue(self.user["id"], "synthetic-hash", "synthetic-device", time() + 900)
        snapshot = backup_central(self.root)
        source = self.root / "central.sqlite3"
        original = source.read_bytes()
        backup_bytes = (snapshot / "central.sqlite3").read_bytes()
        target = self.root / "isolated"
        argv = [
            "stage-restore",
            "--data-dir",
            str(self.root),
            "--backup-dir",
            str(snapshot),
            "--restore-dir",
            str(target),
            "--upgrade-schema",
        ]
        with redirect_stdout(StringIO()):
            self.assertEqual(portable.main([*argv, "--dry-run"]), 0)
            self.assertFalse(target.exists())
            self.assertEqual(portable.main(argv), 0)
        with redirect_stderr(StringIO()):
            self.assertEqual(portable.main(argv), 1)
            with self.assertRaises(SystemExit):
                portable.main(["backup", "--upgrade-schema"])
        staged = target / "central.sqlite3"
        self.assertEqual(inspect_database(staged), (SCHEMA_VERSION, True))
        self.assertEqual(inspect_restore(target)["authorization"], "isolated")
        with self.assertRaisesRegex(ValueError, "isolated"):
            require_released(staged)
        self.assertIsNone(CentralRepository(staged).identity("synthetic-device"))
        self.assertIsNotNone(self.repo.identity("synthetic-device"))
        with CentralRepository.inspect(staged) as db:
            self.assertEqual(
                tuple(db.execute("SELECT operation_id,state,executor_id FROM central_operations").fetchone()),
                ("historical-id", "unknown", None),
            )
            self.assertFalse(db.execute("SELECT 1 FROM central_batches").fetchone())
        self.assertEqual(reconcile(target, source)["conflicts"], [])
        self.assertEqual(inspect_restore(target)["authorization"], "isolated")
        self.assertEqual(reconcile(target, source, apply=True)["authorization"], "released")
        require_released(staged)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual((snapshot / "central.sqlite3").read_bytes(), backup_bytes)
        self.assertEqual(verify_backup(snapshot, self.root / "backup-key"), 21)
        self.assertEqual(verify_backup(backup_central(target), target / "backup-key"), SCHEMA_VERSION)

    def test_upgrade_failure_or_changed_copy_leaves_no_directory(self):
        from codex_rc.central import backup

        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, 21)
        snapshot = backup_central(self.root)
        target = self.root / "bad-upgrade"
        source = self.root / "central.sqlite3"
        original = source.read_bytes()
        copy = backup._copy_private

        def corrupt(src, dst):
            copy(src, dst)
            with dst.open("ab") as out:
                out.write(b"changed")

        upgrade = CentralRepository.upgrade

        def fail(db, version, **options):
            upgrade(db, version, **options)
            if options.get("allow_upgrade"):
                raise ValueError("simulated migration interruption")

        for context, expected in (
            (patch.object(backup, "_copy_private", corrupt), "changed during staging"),
            (patch.object(CentralRepository, "upgrade", staticmethod(fail)), "migration interruption"),
        ):
            with context, self.assertRaisesRegex(ValueError, expected):
                stage_restore(snapshot, target, self.root / "backup-key", upgrade_schema=True)
            self.assertFalse(target.exists())
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(list(self.root.glob(".restore-*")))
            self.assertEqual(verify_backup(snapshot, self.root / "backup-key"), 21)

    def test_v20_restore_does_not_reactivate_personal_recovery_proofs(self):
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
            db.execute(
                "INSERT INTO account_recovery VALUES(?,?,?,?)",
                (self.user["id"], "fixture-digest", "personal-phrase", "fixture-answer-hash"),
            )
        snapshot = backup_central(self.root)
        recovered = self.root / "staged-v20-recovery"
        self.assertEqual(verify_backup(snapshot, self.root / "backup-key"), SCHEMA_VERSION)
        stage_restore(snapshot, recovered, self.root / "backup-key")
        with CentralRepository(recovered / "central.sqlite3").db() as db:
            self.assertIsNone(db.execute("SELECT * FROM account_recovery").fetchone())
        with self.repo.db() as db:
            self.assertIsNotNone(db.execute("SELECT * FROM account_recovery").fetchone())

    def test_restore_reconciles_against_current_authority_without_reenabling_users(self):
        from codex_rc.recovery import inspect_restore, reconcile

        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
        user = self.repo.create_user("fixture-member", "synthetic-hash")
        snapshot = backup_central(self.root)
        recovered = self.root / "staged-reconciliation"
        stage_restore(snapshot, recovered, self.root / "backup-key")
        self.repo.set_enabled(user["id"], False)
        self.assertEqual(inspect_restore(recovered)["authorization"], "isolated")
        preview = reconcile(recovered, self.root / "central.sqlite3")
        self.assertEqual(preview["conflicts"], [])
        self.assertEqual(preview["changes"]["disabledUsers"], 1)
        self.assertEqual(inspect_restore(recovered)["authorization"], "isolated")
        result = reconcile(recovered, self.root / "central.sqlite3", apply=True)
        self.assertEqual(result["authorization"], "released")
        with CentralRepository(recovered / "central.sqlite3").db() as db:
            self.assertFalse(db.execute("SELECT enabled FROM users WHERE id=?", (user["id"],)).fetchone()[0])
        with self.repo.db() as db:
            self.assertFalse(db.execute("SELECT enabled FROM users WHERE id=?", (user["id"],)).fetchone()[0])

    def test_missing_tampered_and_nonprivate_keys_fail_closed(self):
        snapshot = backup_central(self.root)
        key = self.root / "backup-key"
        original = key.read_bytes()
        key.write_bytes(b"x" * 32)
        with self.assertRaises(ValueError):
            verify_backup(snapshot, self.root / "backup-key")
        key.write_bytes(original)
        key.chmod(0o644)
        with self.assertRaises(ValueError):
            verify_backup(snapshot, self.root / "backup-key")
        self.assertTrue(self.repo.has_admin())

    def test_wrong_vault_key_never_creates_usable_backup(self):
        (self.root / "vault-key").write_bytes(b"x" * 32)
        with self.assertRaises(ValueError):
            backup_central(self.root)
        self.assertEqual(list((self.root / "backups").iterdir()), [])

    def test_cli_requires_explicit_central_and_no_changes_for_dry_run(self):
        with patch.dict(os.environ, {"CODEX_RC_CENTRAL_DIR": str(self.root)}, clear=False):
            with redirect_stdout(StringIO()):
                self.assertEqual(main(["backup", "--mode", "central", "--dry-run"]), 0)
            self.assertFalse((self.root / "backups").exists())
            with redirect_stdout(StringIO()):
                self.assertEqual(main(["backup", "--mode", "central"]), 0)
            snapshot = next((self.root / "backups").iterdir())
            with redirect_stdout(StringIO()):
                self.assertEqual(
                    main(["verify-backup", "--mode", "central", "--backup-dir", str(snapshot)]), 0
                )


class DeploymentModeTests(unittest.TestCase):
    def test_independent_units_directories_and_modes(self):
        self.assertEqual(unit_name(), "codex-rc.service")
        with self.assertRaises(ValueError):
            unit_name("local")
        with patch.dict(os.environ, {"CODEX_RC_MODE": "local"}):
            self.assertEqual(main(["doctor", "--mode", "central"]), 1)

    def test_per_user_request_budget_cannot_be_bypassed_by_multiple_devices(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = CentralRepository(Path(tmp) / "central.sqlite3")
            auth = CentralAuth(repo, b"x" * 32)
            users = [
                CentralIdentity("fixture-owner", "fixture", "member", "workspace", f"device-{i}", time())
                for i in range(4)
            ]
            for identity in users[:3]:
                for _ in range(600):
                    auth.limit(identity)
            with self.assertRaises(HTTPException) as limited:
                auth.limit(users[-1])
            self.assertEqual(limited.exception.status_code, 429)
            # A different account is not starved by this owner's request budget.
            auth.limit(CentralIdentity("other-owner", "fixture2", "member", "workspace2", "other", time()))

    def test_read_budget_is_shared_and_released(self):
        budget = ReadBudget()
        for target in ("a", "b", "c"):
            for _ in range(4):
                budget.acquire("owner", target)
        with self.assertRaises(HTTPException):
            budget.acquire("owner", "new")
        with self.assertRaises(HTTPException):
            budget.acquire("different", "a")
        budget.acquire("different", "d")
        budget.release("owner", "a")
        budget.acquire("owner", "new")
        for target, count in list(budget.targets.items()):
            owner = "different" if target == "d" else "owner"
            for _ in range(count):
                budget.release(owner, target)
        self.assertEqual(budget.targets, {})
        self.assertEqual(budget.owners, {})


class RpcResourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect_during_send_consumes_orphaned_response_exception(self):
        import asyncio
        from codex_rc.rpc import AppServer

        rpc = AppServer(None, lambda *_: None)
        errors = []
        loop = asyncio.get_running_loop()
        old_handler = loop.get_exception_handler()
        loop.set_exception_handler(lambda _, context: errors.append(context))
        try:

            async def interrupted_send(*args, **kwargs):
                for waiter in rpc.waiters.values():
                    waiter.set_exception(ConnectionError("fixture disconnect"))
                raise ConnectionError("fixture send failed")

            rpc.send = interrupted_send
            with self.assertRaises(ConnectionError):
                await rpc.request("fixture", {})
            await asyncio.sleep(0)
            self.assertEqual(rpc.waiters, {})
            self.assertEqual(errors, [])
        finally:
            loop.set_exception_handler(old_handler)
