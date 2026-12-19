import hashlib
import importlib.util
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "assemble_linux_release", Path(__file__).resolve().parents[1] / "scripts/assemble-linux-release.py"
)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class LinuxReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.candidate = self.root / "candidate"
        self.candidate.mkdir()
        self.output = self.root / "dist"
        self.executable = self.candidate / "codex-rc-linux-amd64"
        self.executable.write_bytes(b"synthetic package")
        self.template = self.root / "examples/central.toml"
        self.template.parent.mkdir()
        self.template.write_text("# public configuration\n")
        service = self.root / "examples/linux/codex-rc.service"
        service.parent.mkdir()
        service.write_text("# public service\n")
        self.guide = service.with_name("README.md")
        self.guide.write_text("# Codex RC 安装指南\n", encoding="utf-8")
        self.license = self.root / "LICENSE"
        self.license.write_bytes((Path(__file__).resolve().parents[1] / "LICENSE").read_bytes())
        self.commit = "a" * 40
        self.report = {
            "commit": self.commit,
            "trackedSourceModified": False,
            "packageSha256": release.digest(self.executable),
            "packageBytes": self.executable.stat().st_size,
            "buildPlatform": {"system": "Linux", "machine": "x86_64"},
            "resources": {"commit": self.commit, "exampleSha256": release.digest(self.template)},
        }

    def assemble(self):
        (self.candidate / "evidence.json").write_text(json.dumps(self.report))
        release.assemble(self.candidate, self.output, self.root, self.commit)

    def test_archive_contains_only_public_files_with_expected_permissions_and_digests(self):
        self.assemble()
        archive = self.output / "codex-rc-linux-amd64.tar.gz"
        self.assertEqual(
            (self.output / "SHA256SUMS").read_text(), f"{release.digest(archive)}  {archive.name}\n"
        )
        with tarfile.open(archive) as tar:
            self.assertEqual(
                set(tar.getnames()),
                {
                    "README.md",
                    "codex-rc",
                    "codex-rc.toml.example",
                    "codex-rc.service",
                    "evidence.json",
                    "SHA256SUMS",
                },
            )
            guide = tar.extractfile("README.md").read()
            self.assertTrue(guide.startswith(self.guide.read_bytes()))
            self.assertIn(b"Copyright (C) 2026 guohao", guide)
            self.assertIn(b"GPL-3.0-only", guide)
            self.assertIn(self.license.read_bytes(), guide)
            self.assertIn(
                f"https://github.com/wanguo99/codex-rc/archive/{self.commit}.tar.gz".encode(), guide
            )
            self.assertIn(
                f"{hashlib.sha256(guide).hexdigest()}  README.md",
                tar.extractfile("SHA256SUMS").read().decode().splitlines(),
            )
            for member in tar.getmembers():
                self.assertTrue(member.isfile())
                self.assertEqual(member.mode, 0o755 if member.name == "codex-rc" else 0o644)
            for row in tar.extractfile("SHA256SUMS").read().decode().splitlines():
                digest, filename = row.split("  ")
                self.assertEqual(hashlib.sha256(tar.extractfile(filename).read()).hexdigest(), digest)
        with self.assertRaises(FileExistsError):
            self.assemble()

    def test_rejects_empty_license(self):
        self.license.write_text("")
        with self.assertRaisesRegex(ValueError, "GPLv3"):
            self.assemble()
        self.assertFalse(list(self.output.iterdir()))

    def test_rejects_wrong_source_architecture_and_tampered_binary(self):
        for field, invalid in (
            ("commit", "b" * 40),
            ("trackedSourceModified", True),
            ("packageSha256", "0" * 64),
        ):
            with self.subTest(field=field):
                original = self.report[field]
                self.report[field] = invalid
                with self.assertRaises(ValueError):
                    self.assemble()
                self.report[field] = original
                self.assertFalse(self.output.exists())
        self.report["buildPlatform"]["machine"] = "aarch64"
        with self.assertRaises(ValueError):
            self.assemble()

    def test_rejects_template_that_no_longer_matches_the_embedded_configuration(self):
        self.template.write_text("# changed\n")
        with self.assertRaises(ValueError):
            self.assemble()
