"""Offline adapter tests. No Docker daemon is required."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import rust_devtool_offline as adapter


FLAGS = [
    "create",
    "--init",
    "--pull=never",
    "--read-only",
    "--tmpfs",
    "/tmp:rw,exec,nosuid,nodev,mode=1777",
    "--network",
    "none",
]
PAYLOAD = ["sha256:" + "4" * 64, "bash", "-c", "echo --tmpfs", "--network", "bridge"]


class OfflineAdapter(unittest.TestCase):
    def setUp(self):
        root = adapter.checked_root(
            Path(os.environ.get("RUST_TMPDIR") or os.environ.get("TMPDIR") or "/builder/RAN")
        )
        owned = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(owned.cleanup)
        self.root = Path(owned.name)

    def test_one_private_mount_per_disconnected_job(self):
        paths = set()
        for _ in range(2):
            result = adapter.adapt_create(FLAGS + PAYLOAD, self.root)
            self.assertEqual(result[:5], FLAGS[:4] + ["--mount"])
            self.assertEqual(result[6:], FLAGS[6:] + PAYLOAD)
            left, path, right = result[5].split(",")
            self.assertEqual((left, right), ("type=bind", "dst=/tmp"))
            fixed = Path(path.removeprefix("src="))
            self.assertEqual(fixed.parent, self.root)
            self.assertEqual(fixed.stat().st_mode & 0o777, 0o700)
            paths.add(fixed)
        self.assertEqual(len(paths), 2)

    def test_missing_guards_or_unrecognized_layout(self):
        for flags in (
            FLAGS[:-1] + ["bridge"],
            FLAGS + ["--net=host"],
            FLAGS[1:],
            FLAGS[:2] + FLAGS[3:],
            FLAGS[:3] + FLAGS[4:],
            FLAGS[:4] + FLAGS[6:],
            FLAGS[:5] + ["/work"] + FLAGS[6:],
            FLAGS + FLAGS[4:6],
        ):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                adapter.adapt_create(flags + PAYLOAD, self.root)
        with self.assertRaises(ValueError):
            adapter.adapt_create(FLAGS + ["unfixed:latest"], self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_no_host_tmp_or_indirect_root(self):
        link = self.root / "link"
        link.symlink_to(self.root, target_is_directory=True)
        for path in (Path("/tmp"), link, Path(".")):
            with self.assertRaises(ValueError):
                adapter.checked_root(path)

    def test_incomplete_status_and_cleanup_on_failure(self):
        def task(args, cwd, env):
            self.assertEqual(args[1:], ["build", "test", "-b", adapter.PROFILES["C"], "--jobs", "3"])
            self.assertEqual((env["OFFLINE"], env["RC_ONLINE_AUDIT"]), ("1", "0"))
            scratch = Path(env["TMPDIR"])
            self.assertEqual(scratch.parent, self.root)
            self.assertTrue((scratch / "docker").is_file())
            return subprocess.CompletedProcess(args, 2)

        with (
            patch.object(adapter.shutil, "which", return_value="/usr/bin/true"),
            patch.object(adapter.subprocess, "run", side_effect=task),
            patch.object(adapter.os, "geteuid", return_value=1000),
        ):
            self.assertEqual(adapter.run("test", "C", 3, self.root), 2)
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
