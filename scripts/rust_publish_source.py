"""F24-080/081/082. Owner-side source authorization, Linux publish lock and baseline.

The fixed launcher supplies an authenticated caller to with_source(). Its only
source binding is config/source-publishers/<caller>.source, a private file
containing one absolute checkout path. Binary inboxes confer no source access.
The standalone --check is for the direct owner and never invokes a build.
"""

import argparse
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys

SHA = re.compile("[0-9a-f]{40}")
CALLER = re.compile("[a-zA-Z_][a-zA-Z0-9_-]{0,63}")
RESIDUE = ("codex-rc.new", "codex-rc.old", "publish-transaction.json")
SCRATCH = ContextVar("publish_scratch", default=None)
# Keep the service, Web and generated contracts together. The native builder
# consumes these Rust-specific inputs in place of the Python packaging recipe.
RUNTIME_PATHS = (
    "rust",
    "backend",
    "frontend",
    "docs/api-v2.json",
    "docs/events-v2.json",
    "examples/central.toml",
    "examples/rust-rc.toml",
    "examples/rust-rc.service",
    "scripts/github-release.pub",
    "scripts/container-build-rust.sh",
    "scripts/rust-builder-image.sh",
    "scripts/rust_scratch.sh",
    "scripts/rust_build_source.py",
    "scripts/rust_candidate_assets.mjs",
    "scripts/rust_candidate_assets.py",
    "scripts/rust_candidate_inventory.py",
    "scripts/rust_linux_candidate.py",
    "scripts/rust_retain_assets.py",
    # Limit exclusions to top-level notes. Files under frontend/public are
    # embedded even when their extension is also used for documentation.
    ":(exclude,glob)rust/*.md",
    ":(exclude,glob)backend/*.md",
    ":(exclude,glob)frontend/*.md",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def directory(path, *, private=True):
    require(
        path.is_absolute() and path == path.resolve(strict=True) and not path.is_relative_to("/tmp"),
        "Expected canonical local directory",
    )
    info = path.lstat()
    require(
        sys.platform == "linux"
        and os.geteuid() == os.getuid() != 0
        and stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.geteuid()
        and not info.st_mode & (0o077 if private else 0o022),
        "Unsafe owner directory",
    )
    return info.st_dev, info.st_ino


def private_file(path, fd):
    info = os.fstat(fd)
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.geteuid()
        and info.st_nlink == 1
        and not info.st_mode & 0o7077
        and os.path.samestat(info, path.lstat()),
        "Unsafe private file",
    )
    return info


def read_private(path, limit=4096, *, tail=False):
    directory(path.parent)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as file:
        info = private_file(path, file.fileno())
        if tail and info.st_size > limit:
            file.seek(info.st_size - limit - 1)
        data = file.read(limit + 2)
        if tail and len(data) > limit:
            data = data.partition(b"\n")[2]
        require(
            0 < len(data) <= limit and private_file(path, file.fileno()).st_ctime_ns == info.st_ctime_ns,
            "Empty, oversized or changed private file",
        )
        return data, (info.st_dev, info.st_ino, info.st_ctime_ns)


def absent(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def assert_no_transaction(root):
    directory(root)
    require(all(absent(root / name) for name in RESIDUE), "Unresolved prior publication")


@contextmanager
def release_lock(root):
    """Share the Rust updater's nonblocking flock. Never unlink the lock or clean up a prior attempt."""
    identity = directory(root)
    path = root / "publish.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        private_file(path, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def check():
            require(directory(root) == identity, "Managed root changed")
            private_file(path, fd)

        check()
        assert_no_transaction(root)
        yield check
        check()
    finally:
        os.close(fd)


@contextmanager
def scratch_directory(path):
    """The fixed launcher deliberately supplies no HOME or TMPDIR."""
    directory(path)
    token = SCRATCH.set(path)
    try:
        yield
    finally:
        SCRATCH.reset(token)


def scratch_path():
    path = SCRATCH.get() or Path(os.environ["TMPDIR"])
    directory(path)
    return path


def git(source, *args, raw=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=60):
    # Never inherit Git overrides, ask for input, refresh the real index, run
    # hooks, or fetch missing objects. Writes are confined to new build snapshots.
    scratch = scratch_path()
    env = {
        "PATH": "/usr/bin:/bin",
        "LANG": "C",
        "TMPDIR": str(scratch),
        "TMP": str(scratch),
        "TEMP": str(scratch),
        "HOME": str(scratch),
        "XDG_CONFIG_HOME": str(scratch),
        "XDG_CACHE_HOME": str(scratch),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_CEILING_DIRECTORIES": str(source.parent),
    }
    result = subprocess.run(
        [
            "/usr/bin/git",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.filemode=true",
            "-c",
            "core.untrackedCache=false",
            *args,
        ],
        cwd=source,
        env=env,
        stdin=stdin,
        stdout=stdout,
        stderr=subprocess.PIPE,
        timeout=timeout,
    )
    require(result.returncode == 0 and not result.stderr, "Local Git verification failed")
    data = result.stdout or b""
    return data if raw else data.removesuffix(b"\n")


def ancestor(source, previous, commit):
    """Require actual commit objects, even for equal IDs or a documentation-only diff."""
    for revision in (previous, commit):
        require(
            isinstance(revision, str)
            and SHA.fullmatch(revision)
            and git(source, "cat-file", "-t", revision) == b"commit",
            "Expected a full local commit identity",
        )
    git(source, "merge-base", "--is-ancestor", previous, commit)


def changed(source, previous, commit):
    """Compare the two trees, including both sides of renames across the runtime boundary."""
    ancestor(source, previous, commit)
    paths = git(
        source,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--name-only",
        "-z",
        previous,
        commit,
        "--",
        *RUNTIME_PATHS,
        raw=True,
    )
    return bool(paths)


def checkout(source):
    identity = directory(source, private=False), directory(source / ".git", private=False)
    for name in ("commondir", "objects/info/alternates", "info/grafts"):
        require(absent(source / ".git" / name), "Expected standalone repository")
    require(
        git(source, "rev-parse", "--show-toplevel") == os.fsencode(source)
        and git(source, "rev-parse", "--absolute-git-dir") == os.fsencode(source / ".git"),
        "Unexpected local checkout",
    )
    return identity


def clean(source):
    records = git(source, "ls-files", "-v", "-z").split(b"\0")
    require(all(row.startswith(b"H ") for row in records if row), "Hidden or conflicted index entries")
    require(
        not git(
            source, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none"
        ),
        "Commit local changes before building",
    )


@dataclass(frozen=True)
class Revision:
    source: Path
    commit: str
    caller: str
    binding: tuple
    checkout: tuple


def local_source(root, caller, *, expected=None):
    require(isinstance(caller, str) and CALLER.fullmatch(caller), "Invalid source publisher")
    directory(root)
    directory(root / "config")
    binding = root / "config/source-publishers" / (caller + ".source")
    raw, stamp = read_private(binding)
    name = raw.decode("utf-8").removesuffix("\n")
    source = Path(name)
    require(
        name == str(source) and not re.search(r"[\x00-\x1f\x7f]", name) and source.is_absolute(),
        "Expected one canonical local path",
    )
    identity = checkout(source)
    commit = git(source, "rev-parse", "--verify", "refs/heads/main^{commit}").decode("ascii")
    clean(source)
    require(
        SHA.fullmatch(commit)
        and git(source, "symbolic-ref", "-q", "HEAD") == b"refs/heads/main"
        and git(source, "rev-parse", "--verify", "HEAD^{commit}") == commit.encode(),
        "Expected the selected local main commit",
    )
    revision = Revision(source, commit, caller, stamp, identity)
    require(
        (expected is None or revision == expected)
        and read_private(binding) == (raw, stamp)
        and checkout(source) == identity,
        "Source authorization or commit changed during build",
    )
    return revision


def with_source(root, caller, *, build=None, accept=None):
    """Keep the same lock across selection, build and handoff to trusted owner code.

    With no callbacks this is a check only. accept(revision, candidate, recheck)
    can check authorization again after preparing its own transaction.
    """
    require((build is None) == (accept is None), "Expected both owner callbacks")
    with release_lock(root) as check_lock:
        revision = local_source(root, caller)

        def recheck():
            check_lock()
            local_source(root, caller, expected=revision)
            check_lock()

        check_lock()
        assert_no_transaction(root)
        if build is None:
            return revision
        candidate = build(revision)
        recheck()
        assert_no_transaction(root)
        return accept(revision, candidate, recheck)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--check", action="store_true", required=True)
    args = parser.parse_args()
    try:
        require("SUDO_USER" not in os.environ, "Use the authenticated launcher for delegated checks")
        revision = with_source(args.root, pwd.getpwuid(os.geteuid()).pw_name)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Local release source rejected ({type(exc).__name__}).\n")
    print(json.dumps({"commit": revision.commit, "branch": "main", "checkOnly": True}))


if __name__ == "__main__":
    main()
