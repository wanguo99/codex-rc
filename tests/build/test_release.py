from io import BytesIO
import hashlib
import os
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.build.common import digest, write
from scripts.build.release import MEMBERS, ancestor, preflight, stage_executable, verify_archive


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.task = SimpleNamespace(
            root=self.root,
            src=self.root,
            check=self.root / "check",
            rust=False,
            data={"dirty": False},
            commit="a" * 40,
            record=lambda **args: args,
        )
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_release_refuses_workspace_and_missing_predecessor(self):
        self.task.data["dirty"] = True
        for mode in ("package", "update"):
            with self.assertRaisesRegex(ValueError, "clean"):
                preflight(self.task, mode)
        self.task.data["dirty"] = False
        with self.assertRaisesRegex(ValueError, "PREVIOUS_EXE"):
            preflight(self.task, "update")
        for sha in ("HEAD", "A" * 40, "a" * 40, ""):
            with self.assertRaisesRegex(ValueError, "predecessor"):
                ancestor(self.task, sha, self.task.commit)
        os.environ.update(PREVIOUS_EXE="missing", RECOVERY_EXE="one:two:three:four")
        with self.assertRaisesRegex(ValueError, "recovery"):
            preflight(self.task, "update")
        self.assertFalse(self.task.check.exists())

    def test_changed_predecessor_and_link(self):
        binary = self.root / "previous"
        binary.write_bytes(b"offline fixture")
        binary.chmod(0o700)
        link = self.root / "link"
        link.symlink_to(binary)
        with self.assertRaisesRegex(ValueError, "trusted"):
            stage_executable(self.task, link, 0)
        write(self.root / "evidence.json", dict(packageSha256=digest(binary), trackedSourceModified=False))
        binary.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "digest"):
            stage_executable(self.task, binary, 0)

    def test_rust_build_accepts_independent_revisions_and_rejects_dirty_or_mismatched_sidecars(self):
        self.task.rust = True
        file = self.root / "previous"
        file.write_text("fixture")
        file.chmod(0o700)
        info = dict(
            os="linux",
            arch="x86_64",
            apiVersion=2,
            commit="a" * 40,
            rustCommit="a" * 40,
            webCommit="b" * 40,
            buildProfile="build",
        )
        write(self.root / "package-info.json", info)
        evidence = dict(
            profile="config-rust-backend-origin-frontend",
            buildProfile="build",
            sourceCommit="a" * 40,
            webCommit="b" * 40,
            dirty=False,
            binarySha256=digest(file),
            packageInfoSha256=digest(self.root / "package-info.json"),
        )
        write(self.root / "build-evidence.json", evidence)
        self.assertEqual(stage_executable(self.task, file, 0), digest(file))
        for index, change in enumerate(
            (
                {"dirty": True},
                {"webCommit": "a" * 40},
                {"buildProfile": "package"},
                {"trackedSourceModified": True},
                {"packageInfoSha256": "0" * 64},
            ),
            1,
        ):
            write(self.root / "build-evidence.json", evidence | change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "predecessor"):
                stage_executable(self.task, file, index)

    def archive(self, extra=False, mode=0o755):
        dist = self.root / "dist"
        dist.mkdir(exist_ok=True)
        archive = dist / "codex-rc-linux-amd64.tar.gz"
        data = {p: p.encode() for p in MEMBERS - {"SHA256SUMS"}}
        data["SHA256SUMS"] = "".join(
            f"{hashlib.sha256(b).hexdigest()}  {n}\n" for n, b in data.items()
        ).encode()
        if extra:
            data["private.key"] = b"synthetic"
        with tarfile.open(archive, "w:gz") as output:
            for path, body in data.items():
                record = tarfile.TarInfo(path)
                record.mode = mode if path == "codex-rc" else 0o644
                record.size = len(body)
                output.addfile(record, BytesIO(body))
        (dist / "SHA256SUMS").write_text(f"{digest(archive)}  {archive.name}\n")
        target = self.root / "release-bin"
        target.mkdir(exist_ok=True)
        (target / "evidence.json").write_bytes(data["evidence.json"])
        (target / "codex-rc-linux-amd64").write_bytes(data["codex-rc"])
        return archive

    def test_outer_inner_candidate_and_member_policy(self):
        archive = self.archive()
        self.assertEqual(verify_archive(self.root), digest(archive))
        (self.root / "release-bin/codex-rc-linux-amd64").write_bytes(b"altered")
        with self.assertRaisesRegex(ValueError, "after assembly"):
            verify_archive(self.root)
        for invalid in (0o644, 0o4755):
            self.archive(mode=invalid)
            with self.assertRaisesRegex(ValueError, "members"):
                verify_archive(self.root)
        self.archive(extra=True)
        with self.assertRaisesRegex(ValueError, "members"):
            verify_archive(self.root)
        archive.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "outer"):
            verify_archive(self.root)
