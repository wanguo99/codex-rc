"""Exercise the Python wheel cache without any registry or container."""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.build import dependencies


class WheelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.task = SimpleNamespace(
            downloads=self.root / "downloads",
            offline=False,
            data={
                "locks": {
                    p: "a" * 64
                    for p in (
                        "requirements.lock",
                        "requirements-package-probe.txt",
                        "requirements-dev.txt",
                        "requirements-test.txt",
                    )
                }
            },
        )
        self.image = self.enterContext(patch.object(dependencies, "image", return_value="base"))
        self.jobs = []
        self.files = []

        def run(task, work, command, *, label, mounts, network=False, **kwargs):
            self.jobs.append((label, network, command))
            path, target, writable = mounts[0]
            self.assertEqual(target, "/cache/wheels")
            self.assertEqual(writable, network)
            if network:
                (path / "dependency.whl").write_bytes(b"wheel")
            else:
                self.files.append(path)
                self.assertIn("pip check", command)
                self.assertIn("PIP_NO_INDEX=1", command)

        self.runner = self.enterContext(patch.object(dependencies, "run", side_effect=run))

    def install(self, **modes):
        dependencies.python(self.task, self.root, **modes)
        return self.files[-1]

    def test_reuse_downloads_but_install_and_check_in_each_task(self):
        first = self.install()
        self.assertEqual(self.install(), first)
        self.assertEqual(
            [j[:2] for j in self.jobs], [("install", True), ("python", False), ("python", False)]
        )
        self.task.offline = True
        self.assertEqual(self.install(), first)
        with self.assertRaisesRegex(ValueError, "Missing offline"):
            self.install(tests=True)
        self.task.offline = False
        dev = self.install(tests=True)
        self.assertIn("requirements-dev.txt", self.jobs[-1][-1])
        candidate = self.install(candidate=True)
        self.assertNotIn("requirements-dev.txt", self.jobs[-1][-1])
        self.assertIn("--target /work/test-client", self.jobs[-1][-1])
        self.assertEqual(len({first, dev, candidate}), 3)
        self.task.data["locks"]["requirements-test.txt"] = "b" * 64
        self.assertNotEqual(self.install(tests=True), dev)
        self.assertNotEqual(self.install(candidate=True), candidate)
        self.assertEqual(self.install(), first)
        self.image.return_value = "other"
        self.assertNotEqual(self.install(), first)
        self.image.return_value = "base"
        self.task.data["locks"]["requirements.lock"] = "c" * 64
        self.assertNotEqual(self.install(), first)

    def test_tampering_and_interrupted_install_do_not_publish_or_fall_back(self):
        original = self.runner.side_effect
        self.runner.side_effect = RuntimeError("interrupted")
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.install()
        self.assertEqual(list((self.task.downloads / "wheels").iterdir()), [])
        self.runner.side_effect = original
        wheel = self.install() / "dependency.whl"
        wheel.write_bytes(b"altered")
        for offline in (False, True):
            self.task.offline = offline
            with self.assertRaisesRegex(ValueError, "Invalid Python wheel cache"):
                self.install()
        wheel.write_bytes(b"wheel")
        extra = wheel.with_name("extra.whl")
        extra.symlink_to(wheel)
        with self.assertRaisesRegex(ValueError, "Unexpected member"):
            self.install()
        self.assertEqual(len(self.jobs), 2)

    def test_prepared_flat_wheels_only_used_for_offline_installs(self):
        folder = self.task.downloads / "wheels"
        self.task.downloads.mkdir(mode=0o700)
        folder.mkdir(mode=0o700)
        (folder / "manual.whl").write_bytes(b"wheel")
        self.task.offline = True
        self.assertEqual(self.install(), folder)
        self.assertEqual(self.jobs[0][:2], ("python", False))
        self.task.offline = False
        self.assertNotEqual(self.install(), folder)
