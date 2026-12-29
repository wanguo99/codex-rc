"""Exercise the shipped ELF and TOML parser without a daemon or a real build."""

from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
A = "config-origin-backend-origin-frontend"
C = "config-rust-backend-origin-frontend"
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
        self.assertEqual(self.cli("--version").strip(), "0.35.14")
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

    def test_rust_branch_can_explicitly_keep_its_directory_without_fallback(self):
        profile = self.directory / (C + ".toml")
        shutil.copyfile(ROOT / "tests/build/profiles" / profile.name, profile)
        (self.root / ".gitignore").write_text("output/\n.local/\n")
        for name in (
            "devtool",
            "devtool.sha256",
            "scripts/build/__init__.py",
            "scripts/build/snapshot.py",
            "scripts/build/common.py",
        ):
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, dest)
        for name in (
            "requirements.lock",
            "requirements-dev.txt",
            "requirements-test.txt",
            "requirements-package-probe.txt",
            "frontend/package.json",
            "frontend/package-lock.json",
            "rust/Cargo.toml",
            "rust/Cargo.lock",
            "docs/api-v2.json",
            "docs/events-v2.json",
        ):
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(name)
        for args in (
            ("init", "-q", "--template="),
            ("add", "."),
            ("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"),
        ):
            subprocess.run(["git", *args], cwd=self.root, check=True)
        self.assertIn("Missing selected source: rust-backend", self.cli("build", "check", "-b", C, ok=False))
        profile.write_text(profile.read_text() + '\nenv.RC_BACKEND.choices.rust = "rust"\n')
        self.cli("build", "check", "-b", C)
        folder = self.root / "output" / C / "build/check"
        info = json.loads((folder / "inputs.json").read_bytes())
        self.assertEqual(info["devtool"]["version"], self.cli("--version").strip())
        self.assertEqual(info["backendDirectory"], "rust")
        self.assertEqual(set(info["sources"]), {"frontend", "rust-backend"})
        self.assertEqual(info["sources"]["rust-backend"]["path"], "rust")
        self.assertEqual(
            info["locks"]["rust-backend/Cargo.lock"], hashlib.sha256(b"rust/Cargo.lock").hexdigest()
        )
        (self.root / "rust/new.rs").write_text("fn main() {}")
        self.cli("build", "check", "-b", C)
        changed = json.loads((folder / "inputs.json").read_bytes())
        self.assertNotEqual(
            info["sources"]["rust-backend"]["digest"], changed["sources"]["rust-backend"]["digest"]
        )
        self.assertTrue(changed["dirty"])
        self.assertTrue((folder / "src/rust/new.rs").is_file())
        self.assertFalse((self.root / "rust-backend").exists())
        (self.root / "versions.json").write_text("{}")
        self.assertIn("Pinned trials require", self.cli("build", "check", "-b", C, ok=False))
        (self.root / "rust-backend").mkdir()
        (self.root / "rust-backend/main.rs").touch()
        self.assertIn("Ambiguous Rust sources", self.cli("build", "check", "-b", C, ok=False))
