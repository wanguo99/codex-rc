"""Exercise the shipped ELF and TOML parser without a daemon or a real build."""

from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
A = "config-origin-backend-origin-frontend"
D = "config-rust-backend-rust-frontend"


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="profiles with spaces ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.directory = self.root / "configs/build"
        self.directory.mkdir(parents=True)
        for file in ("build-baseline.toml", A + ".toml"):
            shutil.copyfile(ROOT / "configs/build" / file, self.directory / file)
        self.binary = ROOT / "devtool"
        self.assertEqual(self.binary.read_bytes()[:4], b"\x7fELF")
        self.assertTrue(os.access(self.binary, os.X_OK))
        with self.binary.open("rb") as stream:
            sha = hashlib.file_digest(stream, "sha256").hexdigest()
        self.assertEqual((ROOT / "devtool.sha256").read_text().split(), [sha, "devtool"])

    def cli(self, *argv, ok=True):
        proc = subprocess.run([self.binary, *argv], cwd=self.root, text=True, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode == 0, ok, proc.stderr)
        return proc.stdout + proc.stderr

    def test_selections(self):
        self.assertEqual(self.cli("--version").strip(), "0.35.13")
        self.cli("build", ok=False)
        self.cli("list", "build", "-b", D, ok=False)
        self.cli("config", "set", "-b", A)
        for path in (ROOT / "tests/build/profiles").glob("*.toml"):
            shutil.copyfile(path, self.directory / path.name)
        self.assertEqual(len(list(self.directory.glob("config-*.toml"))), 4)
        for path in self.directory.glob("config-*.toml"):
            listing = self.cli("list", "build", "-b", path.stem)
            self.assertIn(path.stem, listing)
            for name in (
                "builder-backend",
                "frontend",
                "backend",
                "test-contract",
                "test-integration",
                "package",
                "update",
            ):
                self.assertIn(name, listing)
        self.assertIn(A, self.cli("config", "show"))
        for args in (["-b", D, "-b", A], ["-b", "bad_name"], ["--frontend=origin"], ["unknown"]):
            self.cli("build", *args, ok=False)
        self.cli("config", "clear", "-b")
        self.assertFalse((self.root / "output/build.toml").is_symlink())
