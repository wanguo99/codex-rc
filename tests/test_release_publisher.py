"""Synthetic publication and recovery verification; never touches the real service."""

import importlib.util
import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "release_publisher", Path(__file__).resolve().parents[1] / "scripts/publish-central.py"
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

    def test_independent_publisher_bindings_fail_closed_after_revocation(self):
        directory = self.config.parent / "binary-publishers"
        directory.mkdir(mode=0o700)
        for user in ("first", "second"):
            binding = directory / (user + ".source")
            binding.write_text(str(self.root / user))
            binding.chmod(0o600)
            self.assertEqual(
                PUBLISH.artifact_binding(self.root, user), (self.root / user, directory / (user + ".pem"))
            )
        (directory / "first.source").unlink()
        for user in ("first", "../second", "unknown"):
            with self.assertRaises(RuntimeError):
                PUBLISH.artifact_binding(self.root, user)
        self.assertEqual(PUBLISH.artifact_binding(self.root, "second")[0], self.root / "second")

    def test_release_lock_blocks_concurrent_publisher(self):
        with PUBLISH.release_lock(self.root):
            with self.assertRaises(BlockingIOError):
                with PUBLISH.release_lock(self.root):
                    self.fail("Second release lock should be rejected")
        with PUBLISH.release_lock(self.root):
            pass

    def test_local_main_without_a_remote_rejects_uncommitted_inputs_and_mismatched_head(self):
        source = self.root / "local checkout"
        source.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()

        git("init", "-q", "-b", "main")
        git("config", "user.name", "fixture")
        git("config", "user.email", "fixture@example.invalid")
        (source / "backend").mkdir()
        program = source / "backend/main.py"
        program.write_text("one")
        git("add", ".")
        git("commit", "-qm", "first")
        self.assertEqual(git("remote"), "")
        first = git("rev-parse", "HEAD")
        binding = self.root / "config/release-source"
        binding.write_text(str(source) + "\n")
        binding.chmod(0o600)
        self.assertEqual(PUBLISH.local_source(self.root), (source, first))
        extra = source / "backend/new.py"
        extra.write_text("uncommitted")
        with self.assertRaisesRegex(RuntimeError, "Commit local"):
            PUBLISH.local_source(self.root)
        extra.unlink()
        program.write_text("two")
        git("add", ".")
        with self.assertRaisesRegex(RuntimeError, "Commit local"):
            PUBLISH.local_source(self.root)
        git("commit", "-qm", "second")
        self.assertNotEqual(PUBLISH.local_source(self.root)[1], first)
        with self.assertRaisesRegex(RuntimeError, "changed during build"):
            PUBLISH.local_source(self.root, expected=(source, first))
        git("checkout", "-q", "--detach", first)
        with self.assertRaisesRegex(RuntimeError, "local main"):
            PUBLISH.local_source(self.root)

    def test_release_source_requires_an_explicit_private_local_binding(self):
        binding = self.root / "config/release-source"
        with self.assertRaisesRegex(RuntimeError, "private"):
            PUBLISH.local_source(self.root)
        binding.symlink_to(self.config)
        with self.assertRaisesRegex(RuntimeError, "private"):
            PUBLISH.local_source(self.root)
        binding.unlink()
        binding.write_text("https://example.invalid/project.git")
        binding.chmod(0o644)
        with self.assertRaisesRegex(RuntimeError, "private"):
            PUBLISH.local_source(self.root)
        binding.chmod(0o600)
        with self.assertRaisesRegex(RuntimeError, "local path"):
            PUBLISH.local_source(self.root)
        binding.write_text(str(self.root))
        with self.assertRaisesRegex(RuntimeError, "local checkout"):
            PUBLISH.local_source(self.root)

    def test_local_build_reuses_dependencies_and_smokes_the_exact_candidate(self):
        work = self.root / "work"
        source = work / "source"
        source.mkdir(parents=True)
        (source / "requirements.lock").write_text("example==1\n--find-links https://example.invalid/wheel\n")
        (source / "requirements-package-probe.txt").write_text("packager==2\n")
        candidate = work / "native/codex-rc-linux-amd64"
        candidate.parent.mkdir()
        candidate.write_bytes(b"fixture")
        (candidate.parent / "evidence.json").write_text(
            json.dumps({"packageSha256": PUBLISH.file_hash(candidate), "trackedSourceModified": False})
        )
        commit, previous = "b" * 40, "a" * 40
        PUBLISH.package_info.return_value = {"commit": commit, "previousCommit": previous}
        with patch.object(PUBLISH, "run") as run:
            result = PUBLISH.build_candidate(work, self.root / "origin", commit, self.root / "old", previous)
        self.assertEqual(result, candidate)
        commands = [call.args for call in run.call_args_list]
        self.assertIn("--local", commands[0])
        self.assertIn("--no-hardlinks", commands[0])
        self.assertEqual(commands[1][-2:], ("--detach", commit))
        self.assertFalse(any("fetch" in args or "pull" in args for args in commands))
        pip = next(c for c in commands if "pip" in c and "install" in c)
        self.assertIn("--no-index", pip)
        self.assertIn("--dry-run", pip)
        self.assertEqual(pip[-2:], ("example==1", "packager==2"))
        self.assertIn("--offline", next(c for c in commands if "ci" in c))
        self.assertIn(str(source / "scripts/portable-bundle-smoke.py"), commands[-1])
        self.assertIn(str(candidate), commands[-1])
        PUBLISH.package_info.return_value["commit"] = "c" * 40
        with patch.object(PUBLISH, "run"), self.assertRaisesRegex(RuntimeError, "provenance"):
            PUBLISH.build_candidate(work, self.root / "origin", commit, self.root / "old", previous)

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
