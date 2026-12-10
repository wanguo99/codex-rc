"""Synthetic publication and recovery verification; never touches the real service."""

import importlib.util
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "publish_central", Path(__file__).resolve().parents[1] / "scripts/publish-central.py"
)
PUBLISH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PUBLISH)


class PublishingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.binary = self.root / "codex-rc"
        self.binary.write_bytes(b"old executable")
        self.candidate = self.root / "candidate"
        self.candidate.write_bytes(b"new executable")
        self.config = self.root / "config/central.toml"
        self.config.parent.mkdir()
        self.config.write_text("# synthetic")
        self.digest = PUBLISH.file_hash(self.config)
        self.state = self.root / "state/central"
        self.state.mkdir(parents=True)
        with closing(sqlite3.connect(self.state / "central.sqlite3")) as db, db:
            db.execute("PRAGMA user_version=21")
            db.execute("CREATE TABLE central_operations(state TEXT)")
        self.snapshot = self.state / "backups/central-fixture"
        self.enterContext(
            patch.object(PUBLISH, "package_info", return_value={"schemaVersion": 21, "commit": "a" * 40})
        )
        self.enterContext(patch.object(PUBLISH, "config_command"))
        self.enterContext(patch.object(PUBLISH, "runtime_pid", return_value="1"))
        self.enterContext(patch.object(PUBLISH, "prop", return_value="2"))
        self.enterContext(patch.object(PUBLISH.time, "sleep"))
        self.ctl = self.enterContext(patch.object(PUBLISH, "service"))
        self.backup = self.enterContext(patch.object(PUBLISH, "backup", return_value=self.snapshot))
        self.ready = self.enterContext(patch.object(PUBLISH, "wait_ready"))

    def publish(self):
        PUBLISH.publish_binary(self.root, self.candidate, "b" * 40, "2", self.digest, "1")

    def test_release_lock_blocks_concurrent_publisher(self):
        with PUBLISH.release_lock(self.root):
            with self.assertRaises(BlockingIOError):
                with PUBLISH.release_lock(self.root):
                    self.fail("Second release lock should be rejected")
        with PUBLISH.release_lock(self.root):
            pass

    def test_read_only_idle_guard(self):
        self.assertEqual(PUBLISH.state_check(self.state), 21)
        with closing(sqlite3.connect(self.state / "central.sqlite3")) as db, db:
            db.execute("INSERT INTO central_operations VALUES ('awaiting_confirmation')")
        with self.assertRaisesRegex(RuntimeError, "In-flight"):
            self.publish()
        self.ctl.assert_not_called()
        self.assertEqual(PUBLISH.state_check(self.state, require_idle=False), 21)

    def test_success_cleans_old_only_after_health_and_keeps_data(self):
        old = self.root / "codex-rc.old"
        database = self.state / "central.sqlite3"
        original = database.read_bytes()

        def check(*args):
            self.assertEqual(old.read_bytes(), b"old executable")
            self.assertEqual(self.binary.read_bytes(), b"new executable")
            self.assertTrue((self.root / "publish-transaction.json").is_file())

        self.ready.side_effect = check
        self.publish()
        self.assertEqual(self.binary.read_bytes(), b"new executable")
        self.assertEqual(database.read_bytes(), original)
        PUBLISH.assert_no_transaction(self.root)
        self.ctl.assert_any_call("stop")
        self.ctl.assert_any_call("start")
        self.backup.assert_called_once()

    def test_failed_new_probe_restores_previous_and_removes_failed_candidate(self):
        self.ready.side_effect = [RuntimeError("probe"), None]
        with self.assertRaisesRegex(RuntimeError, "probe"):
            self.publish()
        self.assertEqual(self.binary.read_bytes(), b"old executable")
        PUBLISH.assert_no_transaction(self.root)
        self.assertEqual(self.ready.call_count, 2)

    def test_failed_rollback_retains_transaction(self):
        self.ready.side_effect = RuntimeError("probe")
        with self.assertRaisesRegex(RuntimeError, "probe"):
            self.publish()
        self.assertEqual(self.binary.read_bytes(), b"old executable")
        with self.assertRaisesRegex(RuntimeError, "Unresolved"):
            PUBLISH.assert_no_transaction(self.root)

    def test_unexpected_schema_prevents_automatic_rollback(self):
        def changed(*args):
            with closing(sqlite3.connect(self.state / "central.sqlite3")) as db, db:
                db.execute("PRAGMA user_version=22")
            raise RuntimeError("probe")

        self.ready.side_effect = changed
        with self.assertRaisesRegex(RuntimeError, "manual recovery"):
            self.publish()
        self.assertEqual(self.binary.read_bytes(), b"new executable")
        self.assertEqual((self.root / "codex-rc.old").read_bytes(), b"old executable")

    def test_schema_change_refused_before_switch(self):
        PUBLISH.package_info.return_value = {"schemaVersion": 22, "commit": "a" * 40}
        with self.assertRaisesRegex(RuntimeError, "Schema migration"):
            self.publish()
        self.ctl.assert_not_called()
        PUBLISH.assert_no_transaction(self.root)

    def test_backup_failure_keeps_old(self):
        self.backup.side_effect = RuntimeError("backup failed")
        with self.assertRaisesRegex(RuntimeError, "backup failed"):
            self.publish()
        self.assertEqual(self.binary.read_bytes(), b"old executable")
        PUBLISH.assert_no_transaction(self.root)

    def test_migration_preserves_unit_settings_and_rolls_back(self):
        self.binary.unlink()
        active = self.root / "releases/" / ("a" * 12)
        active.mkdir(parents=True)
        unit = self.root / "codex-rc.service"
        old = self.root / "current"
        unit.write_text(
            f"WorkingDirectory={old}\nEnvironment=PYTHONPATH={old}/backend\nEnvironment=HOME=/fixture\nExecStart={old}/.venv/bin/python -m codex_rc --mode central --config {self.config}\nUMask=0077\n"
        )
        original = unit.read_bytes()
        publisher = self.root / "publisher.py"
        publisher.write_bytes(b"old publisher")
        self.ready.side_effect = RuntimeError("probe")
        with (
            patch.object(PUBLISH, "legacy_pid", return_value="1"),
            patch.object(PUBLISH, "verify_legacy") as verify,
            patch.object(PUBLISH, "run"),
        ):
            with self.assertRaisesRegex(RuntimeError, "probe"):
                PUBLISH.migrate_switch(
                    self.root, active, self.candidate, "b" * 40, "2", self.digest, "1", unit, publisher
                )
        self.assertEqual(unit.read_bytes(), original)
        self.assertEqual(publisher.read_bytes(), b"old publisher")
        self.assertFalse(self.binary.exists())
        self.assertTrue(active.exists())
        verify.assert_called_once()
        PUBLISH.assert_no_transaction(self.root)

    def test_docs_only_remain_noop_front_and_backend_both_build_binary(self):
        mirror = self.root / "source"
        mirror.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", str(mirror), *args], text=True).strip()

        git("init", "-q")
        git("config", "user.name", "fixture")
        git("config", "user.email", "fixture@example.invalid")

        def commit(path, content):
            dest = mirror / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content)
            git("add", ".")
            git("commit", "-qm", "fixture")
            return git("rev-parse", "HEAD")

        start = commit("backend/main.py", "first")
        docs = commit("README.md", "notes")
        self.assertFalse(PUBLISH.changed(mirror, start, docs))
        front = commit("frontend/index.html", "new")
        self.assertTrue(PUBLISH.changed(mirror, docs, front))
        back = commit("backend/main.py", "second")
        self.assertTrue(PUBLISH.changed(mirror, front, back))
        with self.assertRaises(subprocess.CalledProcessError):
            PUBLISH.changed(mirror, back, start)
