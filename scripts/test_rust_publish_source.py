"""F24-080/081. All Git history and publication roots are disposable fixtures."""

import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import rust_publish_source as source


def fixture(test):
    parent = Path(os.environ["TMPDIR"])
    source.directory(parent)
    temporary = tempfile.TemporaryDirectory(dir=parent)
    test.addCleanup(temporary.cleanup)
    return Path(temporary.name)


def git(repo, *args):
    # Only operate on a newly created private fixture. Never discover a parent repository.
    source.require(
        repo.resolve(strict=True).is_relative_to(Path(os.environ["TMPDIR"])), "Not a private fixture"
    )
    return (
        subprocess.check_output(
            [
                "/usr/bin/git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            env={
                "GIT_CEILING_DIRECTORIES": str(repo.parent),
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_ALLOW_PROTOCOL": "",
                "GIT_TERMINAL_PROMPT": "0",
                "HOME": str(repo.parent),
                "PATH": "/usr/bin:/bin",
                **{key: os.environ["TMPDIR"] for key in ("TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME")},
            },
            cwd=repo,
            stdin=subprocess.DEVNULL,
            timeout=15,
        )
        .decode()
        .strip()
    )


def commit(repo, text):
    (repo / "program").write_text(text)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", text)
    return git(repo, "rev-parse", "HEAD")


class LocalSource(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture(self)
        self.root = self.tmp / "instance"
        self.bindings = self.root / "config/source-publishers"
        self.bindings.mkdir(mode=0o700, parents=True)
        self.repo = self.tmp / "trusted local"
        self.repo.mkdir(mode=0o700)
        git(self.repo, "init", "-q", "-b", "main")
        self.sha = commit(self.repo, "first")
        self.caller = pwd.getpwuid(os.getuid()).pw_name
        self.binding = self.bindings / (self.caller + ".source")
        self.binding.write_text(str(self.repo) + "\n")
        self.binding.chmod(0o600)

    def check(self):
        return source.with_source(self.root, self.caller)

    def test_compare_running_commit_not_parent_or_commit_messages(self):
        self.assertFalse(source.changed(self.repo, self.sha, self.sha))
        for name in (
            "README.md",
            "rust/README.md",
            "backend/CHANGELOG.md",
            "frontend/README.md",
            "docs/releases/example.md",
            "tests/test_example.py",
        ):
            file = self.repo / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("fixture")
        docs = commit(self.repo, "runtime")
        self.assertFalse(source.changed(self.repo, self.sha, docs))
        tip = docs
        for name in (
            "rust/src/main.rs",
            "rust/Cargo.lock",
            "rust/Cargo.toml",
            "backend/app.py",
            "frontend/src/app.vue",
            "frontend/public/help.md",
            "frontend/public/a\nb",
            "frontend/package-lock.json",
            "docs/api-v2.json",
            "docs/events-v2.json",
            "examples/rust-rc.toml",
            "scripts/github-release.pub",
            "scripts/container-build-rust.sh",
        ):
            file = self.repo / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(name)
            head = commit(self.repo, "docs")
            self.assertTrue(source.changed(self.repo, tip, head), name)
            tip = head
        latest = commit(self.repo, "unrelated")
        self.assertFalse(source.changed(self.repo, tip, latest))
        self.assertTrue(source.changed(self.repo, self.sha, latest))
        file.rename(self.repo / "docs/moved.md")
        self.assertTrue(source.changed(self.repo, latest, commit(self.repo, "move to docs")))

    def test_divergence_reverse_missing_and_noncommit_rejected_before_diff(self):
        tip = commit(self.repo, "descendant")
        tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        fork = git(self.repo, "commit-tree", tree, "-p", self.sha, "-m", "same tree")
        for old, new in (
            (tip, self.sha),
            (fork, tip),
            (tip, fork),
            (tree, tree),
            ("0" * 40, tip),
            (self.sha[:12], tip),
            ("HEAD", tip),
            (self.sha, "main"),
            ("--help", tip),
        ):
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                source.changed(self.repo, old, new)

    def test_owner_check_no_remote_no_build_no_environment_redirect(self):
        index = self.repo / ".git/index"
        initial = index.stat().st_mtime_ns, index.read_bytes()
        with patch.dict(os.environ, GIT_DIR="invalid", GIT_WORK_TREE="invalid", GIT_INDEX_FILE="invalid"):
            revision = self.check()
            self.assertEqual((revision.source, revision.commit), (self.repo, self.sha))
        self.assertEqual(initial, (index.stat().st_mtime_ns, index.read_bytes()))
        args = [sys.executable, "-B", source.__file__, "--check", "--root", str(self.root)]
        result = subprocess.run(args, check=True, capture_output=True)
        self.assertEqual(json.loads(result.stdout), dict(commit=self.sha, branch="main", checkOnly=True))
        self.assertEqual({p.name for p in self.root.iterdir()}, {"config", "publish.lock"})
        for extra in (["--caller", "other"], ["--source", "other"], ["--publish"]):
            self.assertNotEqual(subprocess.run(args + extra, capture_output=True).returncode, 0)
        with patch.dict(os.environ, SUDO_USER="other"):
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)

    def test_revocation_without_fallback_and_cross_publisher_recheck(self):
        other = self.bindings / "other.source"
        other.write_bytes(self.binding.read_bytes())
        other.chmod(0o600)
        (self.root / "config/release-source").write_bytes(self.binding.read_bytes())
        previous = self.check()
        with self.assertRaises(ValueError):
            source.local_source(self.root, "other", expected=previous)
        self.binding.unlink()
        for caller in (self.caller, "missing", "../other", "other/.", "", "other\n"):
            with self.subTest(caller=caller), self.assertRaises((OSError, ValueError)):
                source.with_source(self.root, caller)
        self.assertEqual(source.with_source(self.root, "other").commit, self.sha)

    def test_binding_permissions_links_and_invalid_paths(self):
        self.binding.chmod(0o640)
        with self.assertRaises(ValueError):
            self.check()
        self.binding.chmod(0o600)
        self.bindings.chmod(0o750)
        with self.assertRaises(ValueError):
            self.check()
        self.bindings.chmod(0o700)
        other = self.tmp / "other"
        self.binding.rename(other)
        for link in (self.binding.hardlink_to, self.binding.symlink_to):
            link(other)
            with self.assertRaises((OSError, ValueError)):
                self.check()
            self.binding.unlink()
        alias = self.tmp / "alias"
        alias.symlink_to(self.repo)
        for name in (
            "",
            "relative",
            "https://example.invalid/code",
            str(alias),
            str(self.repo) + "/.",
            f"{self.repo}\n{self.repo}",
            str(self.tmp),
            str(self.root),
        ):
            self.binding.write_text(name)
            self.binding.chmod(0o600)
            with self.subTest(name=name), self.assertRaises((OSError, ValueError)):
                self.check()

    def test_untracked_modified_staged_and_hidden_changes(self):
        extra = self.repo / "untracked"
        extra.write_text("uncommitted")
        with self.assertRaisesRegex(ValueError, "Commit local"):
            self.check()
        extra.unlink()
        (self.repo / "program").write_text("modified")
        with self.assertRaisesRegex(ValueError, "Commit local"):
            self.check()
        git(self.repo, "update-index", "--assume-unchanged", "program")
        with self.assertRaisesRegex(ValueError, "Hidden"):
            self.check()
        git(self.repo, "update-index", "--no-assume-unchanged", "program")
        git(self.repo, "add", "program")
        with self.assertRaisesRegex(ValueError, "Commit local"):
            self.check()

    def test_detached_or_other_branch_at_same_commit_rejected(self):
        git(self.repo, "update-ref", "refs/heads/other", self.sha)
        git(self.repo, "symbolic-ref", "HEAD", "refs/heads/other")
        with self.assertRaises(ValueError):
            self.check()
        git(self.repo, "update-ref", "--no-deref", "HEAD", self.sha)
        with self.assertRaises(ValueError):
            self.check()

    def test_recheck_blocks_commit_binding_lock_or_residue_change(self):
        def forbidden(*args):
            self.fail("Invalid build handed off")

        def rebind():
            self.binding.unlink()
            self.binding.write_text(str(self.repo))
            self.binding.chmod(0o600)

        for change in (
            lambda: commit(self.repo, "second"),
            rebind,
            lambda: (self.root / "publish.lock").unlink(),
            lambda: (self.root / "codex-rc.old").touch(),
            self.binding.unlink,
        ):
            with self.subTest(change=change), self.assertRaises((ValueError, OSError)):
                source.with_source(self.root, self.caller, build=lambda _: change(), accept=forbidden)
            (self.root / "codex-rc.old").unlink(missing_ok=True)

    def test_lock_spans_build_and_handoff_and_releases_on_failure(self):
        def contend():
            with self.assertRaises(BlockingIOError), source.release_lock(self.root):
                self.fail("Concurrent release")

        def build(revision):
            contend()
            self.assertEqual(revision.commit, self.sha)
            return b"tested"

        def accept(revision, binary, recheck):
            contend()
            self.assertEqual(binary, b"tested")
            recheck()
            self.binding.unlink()
            recheck()
            self.fail("Revoked authorization remained valid")

        with self.assertRaises(FileNotFoundError):
            source.with_source(self.root, self.caller, build=build, accept=accept)
        with source.release_lock(self.root):
            pass

    def test_transaction_and_dangling_links_never_overwritten(self):
        for name in source.RESIDUE:
            path = self.root / name
            path.write_bytes(b"rollback evidence")
            with self.assertRaisesRegex(ValueError, "Unresolved"):
                self.check()
            self.assertEqual(path.read_bytes(), b"rollback evidence")
            path.unlink()
            path.symlink_to(self.tmp / "absent")
            with self.assertRaisesRegex(ValueError, "Unresolved"):
                self.check()
            self.assertTrue(path.is_symlink())
            path.unlink()

    def test_lock_symlink_hardlink_or_public_mode_rejected(self):
        lock = self.root / "publish.lock"
        for link in (lock.hardlink_to, lock.symlink_to):
            link(self.binding)
            with self.assertRaises((OSError, ValueError)):
                self.check()
            lock.unlink()
        lock.touch()
        lock.chmod(0o644)
        with self.assertRaises(ValueError):
            self.check()
        self.assertEqual(self.binding.read_text(), str(self.repo) + "\n")

    def test_success_and_exclusion_in_an_independent_process(self):
        args = [sys.executable, "-B", source.__file__, "--check", "--root", str(self.root)]

        def accept(revision, candidate, recheck):
            self.assertEqual(revision.commit, self.sha)
            self.assertEqual(candidate, self.sha)
            run = subprocess.run(args, capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 1)
            self.assertIn(b"BlockingIOError", run.stderr)
            recheck()
            return candidate

        self.assertEqual(
            source.with_source(self.root, self.caller, build=lambda revision: revision.commit, accept=accept),
            self.sha,
        )
        subprocess.run(args, check=True, capture_output=True, timeout=10)

    def test_unsafe_checkout_modes_and_shared_git_objects(self):
        self.repo.chmod(0o770)
        with self.assertRaises(ValueError):
            self.check()
        self.repo.chmod(0o700)
        for name in ("commondir", "objects/info/alternates", "info/grafts"):
            path = self.repo / ".git" / name
            path.touch()
            with self.assertRaisesRegex(ValueError, "standalone"):
                self.check()
            path.unlink()


if __name__ == "__main__":
    unittest.main()
