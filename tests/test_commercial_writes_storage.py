"""Schema upgrades and recovery use independent synthetic databases."""

from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from codex_rc.central.config import CentralConfig
from codex_rc.central.repository import CentralRepository, SCHEMA_VERSION
from codex_rc.central.web import create_central_app
from codex_rc.recovery import compare_history


class OperationStorageTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "central.sqlite3"
        self.repo = CentralRepository(self.path)
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, 21)
        owner = self.repo.bootstrap_admin("synthetic-owner", "fixture")
        self.target = self.repo.add_placeholder(owner["id"], "Synthetic", "ssh")
        with self.repo.db(write=True) as db:
            db.execute(
                """INSERT INTO central_operations
                (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                 created_at,updated_at,account_scope,actor_device,origin_epoch)
                SELECT ?,id,owner_id,'old-id','thread','settings','old-digest','submitting',
                       1,2,'account','device','epoch' FROM workspaces""",
                (self.target,),
            )

    def test_old_storage_requires_explicit_upgrade_and_preserves_operation(self):
        self.assertEqual(SCHEMA_VERSION, 24)
        with self.assertRaisesRegex(ValueError, "explicit"), self.repo.db(write=True) as db:
            self.repo.upgrade(db, SCHEMA_VERSION)
        with self.repo.db(write=True) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 21)
            original = tuple(db.execute("SELECT * FROM central_operations").fetchone())
            self.repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 24)
            restored = db.execute("SELECT * FROM central_operations").fetchone()
            self.assertEqual(tuple(restored)[: len(original)], original)
            self.assertIsNone(restored["executor_id"])
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        with self.repo.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM central_operations").fetchone()[0], 1)

    def test_browser_upgrade_revokes_v23_devices_and_never_picks_a_winner(self):
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, 23, allow_upgrade=True)
            owner = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
            for device in ("one", "two"):
                db.execute("INSERT INTO devices(id,user_id,created_at) VALUES(?,?,1)", (device, owner))
                db.execute("INSERT INTO web_sessions VALUES(?,?,?,1,9999999999)", (device, owner, device))
            self.repo.upgrade(db, 24, allow_upgrade=True)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0], 0)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM devices WHERE revoked_at IS NULL").fetchone()[0], 0
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM browser_logins").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_operations").fetchone()[0], 1)

    def test_new_schema_is_compared_with_a_staged_old_snapshot(self):
        other = CentralRepository(self.path.with_name("staged.sqlite3"))
        with self.repo.db() as src, other.db() as dst:
            src.backup(dst)
        with other.db(write=True) as db:
            other.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
            db.execute("UPDATE central_operations SET state='unknown'")
        with self.repo.db() as src, other.db(write=True) as dst:
            conflicts = []
            compare_history(src, dst, conflicts)
            self.assertEqual(conflicts, [])
            dst.execute("UPDATE central_operations SET executor_id='different'")
            compare_history(src, dst, conflicts)
            self.assertIn("central_operations", conflicts)

    def test_recovery_policy_upgrade_requires_offline_copy_and_preserves_legacy_default(self):
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, 22, allow_upgrade=True)
        with self.assertRaisesRegex(ValueError, "explicit"), self.repo.db(write=True) as db:
            self.repo.upgrade(db, 23)
        staged = CentralRepository(self.path.with_name("candidate.sqlite3"))
        with self.repo.db() as src, staged.db() as dst:
            src.backup(dst)
        with staged.db(write=True) as db:
            staged.upgrade(db, 23, allow_upgrade=True)
            self.assertEqual(db.execute("SELECT count(*) FROM target_recovery").fetchone()[0], 0)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        with self.repo.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 22)
            self.assertEqual(db.execute("SELECT count(*) FROM central_operations").fetchone()[0], 1)

    def test_restore_rejects_an_earlier_device_policy_or_disconnect(self):
        staged = CentralRepository(self.path.with_name("stale.sqlite3"))
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, 23, allow_upgrade=True)
        with self.repo.db() as src, staged.db() as dst:
            src.backup(dst)
        with self.repo.db(write=True) as src, staged.db() as dst:
            src.execute(
                """INSERT INTO target_recovery(workspace_id,user_id,target_id,policy,revision)
                SELECT id,owner_id,?,'disabled',1 FROM workspaces""",
                (self.target,),
            )
            src.execute(
                """INSERT INTO connection_attempts(target_id,operation_id,created_at,error_code)
                VALUES(?,'stop',100,'manual_disconnect')""",
                (self.target,),
            )
            conflicts = []
            compare_history(src, dst, conflicts)
            self.assertIn("target_recovery", conflicts)
            self.assertIn("connection_attempts", conflicts)

    def test_failed_upgrade_is_atomic(self):
        with self.repo.db(write=True) as db:
            db.execute("CREATE TABLE central_batch_members (unsupported INT)")
        with (
            self.assertRaisesRegex(sqlite3.OperationalError, "already exists"),
            self.repo.db(write=True) as db,
        ):
            self.repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
        with self.repo.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 21)
            self.assertNotIn(
                "executor_id", [r["name"] for r in db.execute("PRAGMA table_info(central_operations)")]
            )

    def test_web_start_cannot_mutate_a_pre_base_schema(self):
        root = self.path.parent
        path = root / "pre-base.sqlite3"
        with patch("codex_rc.central.repository.SCHEMA_VERSION", 17):
            CentralRepository(path)
        config = CentralConfig(path, b"d" * 32, frozenset({"https://localhost"}), root, root, root)
        with self.assertRaisesRegex(ValueError, "explicit"):
            create_central_app(config)
        with CentralRepository.inspect(path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 17)
