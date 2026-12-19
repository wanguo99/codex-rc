"""An untrusted inbox can supply bytes but cannot select the deployment key or commands."""

import io
import json
import hashlib
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

release = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/binary-release.py"))


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.public = self.root / "public.pem"
        self.key = self.root / "key"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", self.key], check=True)
        subprocess.run(["openssl", "pkey", "-in", self.key, "-pubout", "-out", self.public], check=True)
        self.public.chmod(0o600)
        self.old = dict(commit="a" * 40, schemaVersion=22, version="0.0.3-rc")
        self.info = dict(
            commit="b" * 40, previousCommit=self.old["commit"], schemaVersion=22, version="0.0.3"
        )
        self.inspect = Mock(return_value=dict(self.info, sqliteVersion="3.54.1"))
        self.archive = self.root / release["ARCHIVE"]
        binary = b"synthetic"
        evidence = dict(
            resources=self.info,
            sqliteVersion="3.54.1",
            commit=self.info["commit"],
            trackedSourceModified=False,
            buildPlatform=dict(system="Linux", machine="x86_64"),
            packageSha256=hashlib.sha256(binary).hexdigest(),
            packageBytes=len(binary),
        )
        with tarfile.open(self.archive, "w:gz") as tar:
            for name in release["FILES"]:
                data = json.dumps(evidence).encode() if name == "evidence.json" else binary
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
        release["sign"](self.root, self.key, "0.0.3")

    def prepare(self):
        work = self.root / "private"
        work.mkdir()
        return release["prepare"](self.root, work, self.public, self.old, self.inspect)

    def test_verified_private_copy(self):
        binary, commit = self.prepare()
        self.assertEqual(binary.read_bytes(), b"synthetic")
        self.assertEqual(commit, "b" * 40)
        self.inspect.assert_called_once_with(binary)

    def test_modified_signature_never_executes(self):
        (self.root / release["SIGNATURE"]).write_bytes(b"x" * 64)
        with self.assertRaises(subprocess.CalledProcessError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_replaced_archive_never_executes(self):
        self.archive.write_bytes(b"fake")
        with self.assertRaises(ValueError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_symlink_rejected(self):
        self.archive.unlink()
        self.archive.symlink_to(self.public)
        with self.assertRaises(OSError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_wrong_base_rejected(self):
        self.old["commit"] = "c" * 40
        with self.assertRaises(ValueError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_downgrade_rejected(self):
        self.old["version"] = "0.1.0"
        with self.assertRaises(ValueError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_wrong_database_rejected(self):
        self.old["schemaVersion"] = 23
        with self.assertRaises(ValueError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_unsafe_tar_member_rejected(self):
        with tarfile.open(self.archive, "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("../escape"))
        with self.assertRaises(ValueError):
            release["unpack"](self.archive, self.root / "out")
