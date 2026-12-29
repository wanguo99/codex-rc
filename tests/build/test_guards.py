"""Regression tests for cache boundaries, invocation identity and job isolation."""

import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.build.artifacts import receipt, web_key
from scripts.build.common import Task, read, write
from scripts.build.containers import run
from scripts.build.frontend import cache_files

ROOT = Path(__file__).resolve().parents[2]


class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_cache_rejects_unlisted_entries_and_linked_report(self):
        root = self.root
        (root / "dist").mkdir()
        for file in ("budget-report.json", "dependency-report.json", "assets-manifest.json"):
            (root / file).write_text("{}")
        self.assertEqual(len(cache_files(root, False)), 3)
        with self.assertRaisesRegex(ValueError, "member"):
            cache_files(root, True)
        (root / "budget-graph.json").write_text("[]")
        self.assertEqual(len(cache_files(root, True)), 4)
        outside = root / "assets-manifest.json"
        link = root / "budget-report.json"
        link.unlink()
        link.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "Non-regular"):
            cache_files(root, True)
        (root / "extra").mkdir()
        with self.assertRaisesRegex(ValueError, "member"):
            cache_files(root, True)

    def test_web_inputs_exclude_backend_only_modification(self):
        web = dict(commit="a" * 40, path="frontend", digest="1" * 64)
        task = SimpleNamespace(
            src=ROOT,
            frontend="frontend",
            data={
                "sources": {"frontend": web, "backend": {}},
                "dirty": False,
                "locks": {"frontend/package-lock.json": "one"},
            },
        )
        expected = web_key(task, "image")
        task.data["dirty"] = True
        task.data["sources"]["backend"]["digest"] = "changed"
        task.data["locks"]["requirements.lock"] = "changed"
        self.assertEqual(expected, web_key(task, "image"))
        self.assertNotEqual(expected, web_key(task, "new image"))
        task.data["locks"]["frontend/package-lock.json"] = "two"
        self.assertNotEqual(expected, web_key(task, "image"))
        task.data["locks"]["frontend/package-lock.json"] = "one"
        web["digest"] = "2" * 64
        self.assertNotEqual(expected, web_key(task, "image"))

    def test_job_has_no_host_credentials_and_no_network_by_default(self):
        (self.root / "passwd").touch()
        task = SimpleNamespace(name="frontend", build=self.root, offline=True)
        builder = "sha256:" + "1" * 64
        with (
            patch.dict(os.environ, {"BUILD_JOBS": "3", "GITHUB_TOKEN": "synthetic", "HOME": "/private"}),
            patch("scripts.build.containers._supervise") as docker,
        ):
            run(task, self.root, "true", builder=builder)
            args = docker.call_args.args[0]
            self.assertEqual(args[args.index("--network") + 1], "none")
            self.assertIn("--read-only", args)
            self.assertIn("--cap-drop=ALL", args)
            self.assertIn("BUILD_JOBS=3", args)
            self.assertIn("CARGO_BUILD_JOBS=3", args)
            self.assertNotIn("synthetic", " ".join(args))
            self.assertNotIn("/private", " ".join(args))
            self.assertNotIn("docker.sock", " ".join(args))
            for label in ("compile", "install"):
                with self.assertRaises(ValueError):
                    run(task, self.root, "false", builder=builder, label=label, network=True)
            self.assertEqual(docker.call_count, 1)

    def test_job_failure_and_interruption_leave_no_success_receipt(self):
        for code in (1, 2, 130):
            with self.subTest(code=code):
                task = SimpleNamespace(
                    name="test", reports=self.root / str(code), record=lambda **fields: fields
                )
                with self.assertRaises((subprocess.CalledProcessError, SystemExit)), receipt(task):
                    if code == 130:
                        raise SystemExit(code)
                    raise subprocess.CalledProcessError(code, ["fixture"])
                record = read(task.reports / "test.json")
                self.assertEqual(record["exitCode"], code)
                self.assertNotEqual(record["status"], "verified")

    def test_replaced_snapshot_receipt_is_rejected(self):
        task = SimpleNamespace(
            src=Path.cwd(), check=self.root / "check", root=self.root, profile="test", backend_dir="backend"
        )
        inputs = dict(
            run="20261229T000000Z-" + "0" * 32,
            profile="test",
            backendDirectory="backend",
            commit="a" * 40,
            dirty=False,
            snapshot="f" * 64,
        )
        write(task.check / "inputs.json", inputs)
        path = self.root / ".local/acceptance" / inputs["run"] / task.profile / "inputs.json"
        write(path, inputs | {"dirty": True})
        with self.assertRaisesRegex(ValueError, "Snapshot receipt"):
            Task.load(task)
        write(path, inputs)
        with patch("scripts.build.snapshot.verify_frozen") as verify:
            self.assertIs(Task.load(task), task)
            verify.assert_called_once_with(task.src, inputs["commit"], inputs["snapshot"])
        for value in ("rust", "rust-backend"):
            write(task.check / "inputs.json", inputs | {"backendDirectory": value})
            with self.assertRaisesRegex(ValueError, "Wrong backend directory"):
                Task.load(task)
        write(task.check / "inputs.json", inputs | {"run": "../bad"})
        with self.assertRaisesRegex(ValueError, "identity"):
            Task.load(task)
