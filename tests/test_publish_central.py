"""Synthetic release control verification; never touches the real service."""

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
        self.active = self.root / "releases/active"
        self.candidate = self.root / "static-releases/candidate"
        for release, value in ((self.active, b"old"), (self.candidate, b"new")):
            (release / "frontend/dist").mkdir(parents=True)
            (release / "docs").mkdir()
            for name in ("api-v2.json", "events-v2.json"):
                (release / "docs" / name).write_text("{}")
            (release / "frontend/dist/index.html").write_bytes(value)
            (release / ".build-assets").write_bytes(value)
            (release / "frontend/.static-asset-retention.json").write_bytes(value)
            (release / "frontend/.frontend-release").write_bytes(value)
        (self.active / ".ready").write_text("a" * 40)
        (self.root / "current").symlink_to(self.active)
        self.state = self.root / "state/central"
        self.state.mkdir(parents=True)
        with closing(sqlite3.connect(self.state / "central.sqlite3")) as db, db:
            db.execute("PRAGMA user_version=21")
            db.execute("CREATE TABLE central_operations(state TEXT)")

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
            PUBLISH.state_check(self.state)
        self.assertEqual(PUBLISH.state_check(self.state, require_idle=False), 21)

    def test_static_success_keeps_previous_directory_and_metadata(self):
        with patch.object(PUBLISH, "runtime_pid", return_value="1"), patch.object(PUBLISH, "verify"):
            PUBLISH.publish_static(self.root, self.active, self.candidate, "b" * 40, "2", b"config", "1")
        self.assertEqual((self.active / "frontend/dist/index.html").read_bytes(), b"new")
        self.assertEqual((self.active / "frontend/.frontend-release").read_bytes(), b"new")
        self.assertEqual((self.candidate / "previous-dist/index.html").read_bytes(), b"old")

    def test_static_probe_failure_restores_old_content_and_metadata(self):
        with (
            patch.object(PUBLISH, "runtime_pid", return_value="1"),
            patch.object(PUBLISH, "verify", side_effect=[RuntimeError("probe"), None]),
        ):
            with self.assertRaisesRegex(RuntimeError, "probe"):
                PUBLISH.publish_static(self.root, self.active, self.candidate, "b" * 40, "2", b"config", "1")
        self.assertEqual((self.active / "frontend/dist/index.html").read_bytes(), b"old")
        self.assertEqual((self.active / "frontend/.frontend-release").read_bytes(), b"old")
        self.assertEqual((self.candidate / "frontend/dist/index.html").read_bytes(), b"new")

    def test_backend_schema_change_refused_before_service_switch(self):
        with (
            patch.object(PUBLISH, "run", return_value="22") as run,
            patch.object(PUBLISH, "switch") as switch,
        ):
            with self.assertRaisesRegex(RuntimeError, "Schema migration"):
                PUBLISH.publish_backend(self.root, self.active, self.candidate, "b" * 40, "2", b"config", "1")
        run.assert_called_once()
        switch.assert_not_called()
        self.assertEqual(PUBLISH.active_release(self.root), self.active)

    def test_backend_probe_failure_rolls_back_pointer_without_changing_database(self):
        candidate = self.root / "releases/candidate"
        self.candidate.rename(candidate)
        config = self.root / "config/central.toml"
        config.parent.mkdir()
        config.write_text("# fixture")
        digest = PUBLISH.file_hash(config)
        database = self.state / "central.sqlite3"
        original = database.read_bytes()

        def fake_run(*args, **kwargs):
            if kwargs.get("capture"):
                return "21" if "SCHEMA_VERSION" in " ".join(args) else "/fixture/backup\n21"
            return None

        with (
            patch.object(PUBLISH, "run", side_effect=fake_run),
            patch.object(PUBLISH, "runtime_pid", return_value="1"),
            patch.object(PUBLISH, "verify", side_effect=[RuntimeError("probe"), None]),
            patch.object(PUBLISH.time, "sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "probe"):
                PUBLISH.publish_backend(self.root, self.active, candidate, "b" * 40, "2", digest, "1")
        self.assertEqual(PUBLISH.active_release(self.root), self.active)
        self.assertEqual(database.read_bytes(), original)

    def test_release_kind_tracks_runtime_separately_from_docs(self):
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
        start = commit("frontend/index.html", "old")
        (self.active / ".ready").write_text(start)
        (self.active / "frontend/.frontend-release").write_text(start)
        docs = commit("README.md", "notes")
        self.assertEqual(PUBLISH.release_kind(mirror, self.active, docs), "unchanged")
        front = commit("frontend/index.html", "new")
        self.assertEqual(PUBLISH.release_kind(mirror, self.active, front), "static")
        (self.active / "frontend/.frontend-release").write_text(front)
        self.assertEqual(PUBLISH.release_kind(mirror, self.active, front), "unchanged")
        back = commit("backend/main.py", "second")
        self.assertEqual(PUBLISH.release_kind(mirror, self.active, back), "backend")
        with self.assertRaises(subprocess.CalledProcessError):
            PUBLISH.release_kind(mirror, self.active, start)
