from contextlib import chdir
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from scripts.build.snapshot import entries, freeze, git, revision, sources, verify_frozen
from scripts.build.common import Task, key, write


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
        verify_frozen(self.src, self.commit, key(files))
        self.assertEqual(set(files), {".gitignore", "frontend/file one", "frontend/new file"})
        self.assertTrue(os.access(self.src / "frontend/new file", os.X_OK))
        self.assertEqual((self.src / "frontend/file one").read_text(), "actual")
        self.assertEqual(self.git("ls-files", "-s"), index)
        file.write_text("after")
        verify_frozen(self.src, self.commit, key(files))
        self.assertEqual((self.src / "frontend/file one").read_text(), "actual")
        self.assertEqual(git(self.src, "remote"), b"")

    def test_task_rechecks_bytes_mode_and_members_without_trusting_gitignore(self):
        files, _ = self.snapshot()
        task = SimpleNamespace(
            src=self.src, check=self.src.parent, root=self.root, profile="test", backend_dir="rust"
        )
        data = dict(
            profile="test",
            backendDirectory="rust",
            run="20261229T000000Z-" + "0" * 32,
            commit=self.commit,
            snapshot=key(files),
            dirty=False,
        )
        write(task.check / "inputs.json", data)
        write(task.root / ".local/acceptance" / data["run"] / "test/inputs.json", data)
        source = self.src / "frontend/file one"
        with chdir(self.src):
            self.assertIs(Task.load(task), task)
            task.backend_dir = "rust-backend"
            with self.assertRaisesRegex(ValueError, "Wrong backend directory"):
                Task.load(task)
            task.backend_dir = "rust"
            source.write_text("INITIAL")
            with self.assertRaisesRegex(ValueError, "snapshot mismatch"):
                Task.load(task)
            source.write_text("initial")
            source.chmod(0o755)
            with self.assertRaisesRegex(ValueError, "snapshot mismatch"):
                Task.load(task)
            source.chmod(0o644)
            for name in ("new-root-file", ".env", "ignored/extra", "frontend/dist/index.html"):
                extra = self.src / name
                extra.parent.mkdir(exist_ok=True)
                extra.touch()
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "snapshot mismatch"):
                    Task.load(task)
                extra.unlink()
                if extra.parent != self.src:
                    extra.parent.rmdir()
            self.assertIs(Task.load(task), task)
            source.unlink()
            with self.assertRaisesRegex(ValueError, "snapshot mismatch"):
                Task.load(task)

    def test_frozen_history_is_available_but_the_revision_cannot_change(self):
        previous = self.commit
        self.git(
            "-c",
            "user.name=fixture",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "next",
        )
        self.commit = revision(self.root)
        files, _ = self.snapshot()
        git(self.src, "update-ref", "refs/heads/history", previous)
        verify_frozen(self.src, self.commit, key(files))
        self.assertEqual(git(self.src, "show", "history:frontend/file one"), b"initial")
        git(self.src, "update-ref", "--no-deref", "HEAD", previous)
        with self.assertRaisesRegex(ValueError, "HEAD mismatch"):
            verify_frozen(self.src, self.commit, key(files))

    def test_frozen_empty_directories_links_and_special_files_are_rejected(self):
        files, _ = self.snapshot()
        extra = self.src / "frontend/extra"
        extra.mkdir()
        with self.assertRaisesRegex(ValueError, "empty frozen directory"):
            verify_frozen(self.src, self.commit, key(files))
        extra.rmdir()
        for folder in (self.src, self.src / ".git"):
            member = folder / "unexpected"
            for target in (self.web, self.web / "old", self.web / "absent"):
                member.symlink_to(target)
                with self.subTest(target=target), self.assertRaisesRegex(ValueError, "frozen"):
                    verify_frozen(self.src, self.commit, key(files))
                member.unlink()
        os.mkfifo(extra)
        with self.assertRaisesRegex(ValueError, "Non-regular"):
            verify_frozen(self.src, self.commit, key(files))
        extra.unlink()
        metadata = self.src / ".git"
        metadata.rename(self.src.parent / "history")
        with self.assertRaisesRegex(ValueError, "Missing frozen repository"):
            verify_frozen(self.src, self.commit, key(files))
        metadata.symlink_to(self.src.parent / "history")
        with self.assertRaisesRegex(ValueError, "Linked frozen directory"):
            verify_frozen(self.src, self.commit, key(files))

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
