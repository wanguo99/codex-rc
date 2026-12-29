import os
from pathlib import Path
import tempfile
import unittest

from scripts.build.snapshot import entries, freeze, git, revision, sources
from scripts.build.common import write


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "dev space"
        self.root.mkdir()
        self.web = self.root / "frontend"
        self.web.mkdir()
        (self.web / "file one").write_text("initial")
        (self.web / "old").touch()
        (self.root / ".gitignore").write_text(".local/\nignored/\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
        self.commit = revision(self.root)
        self.src = self.root.parent / "snapshot"

    def git(self, *args):
        return git(self.root, *args)

    def snapshot(self):
        return freeze(self.root, self.src, self.commit)

    def test_dirty_snapshot(self):
        file = self.web / "file one"
        file.write_text("staged")
        self.git("add", file)
        file.write_text("actual")
        new = self.web / "new file"
        new.write_text("new")
        new.chmod(0o755)
        (self.web / "old").unlink()
        for folder in ("dist", "node_modules", "ignored", "target"):
            (self.web / folder).mkdir()
            (self.web / folder / "unused").touch()
        for name in (".env.local", "private.pem", "test.db", "id_ed25519", ".npmrc"):
            (self.web / name).touch()
        index = self.git("ls-files", "-s")
        files, dirty = self.snapshot()
        self.assertTrue(dirty)
        self.assertEqual(set(files), {".gitignore", "frontend/file one", "frontend/new file"})
        self.assertTrue(os.access(self.src / "frontend/new file", os.X_OK))
        self.assertEqual((self.src / "frontend/file one").read_text(), "actual")
        self.assertEqual(self.git("ls-files", "-s"), index)
        file.write_text("after")
        self.assertEqual((self.src / "frontend/file one").read_text(), "actual")
        self.assertEqual(git(self.src, "remote"), b"")

    def test_clean_pinned_source(self):
        files, dirty = self.snapshot()
        self.assertFalse(dirty)
        source = dict(
            commit=self.commit,
            path="frontend",
            tree=self.git("rev-parse", "HEAD:frontend").decode().strip(),
            rootTree=self.git("rev-parse", "HEAD^{tree}").decode().strip(),
        )
        write(self.src / "versions.json", {"sources": {"frontend": source}})
        sources(self.root, self.src, self.commit, ["frontend"], files)
        (self.src / "frontend/old").write_text("bad")
        with self.assertRaisesRegex(ValueError, "Changed pinned"):
            sources(self.root, self.src, self.commit, ["frontend"], files)

    def test_refuse_symlink_and_missing_source(self):
        (self.web / "escape").symlink_to(self.root / ".git/config")
        with self.assertRaisesRegex(ValueError, "linked input"):
            dict(entries(self.root))
        with self.assertRaisesRegex(ValueError, "Missing selected"):
            sources(self.root, self.src, self.commit, ["rust-backend"], {})
