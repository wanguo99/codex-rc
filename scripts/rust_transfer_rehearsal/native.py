"""Run explicit offline maintenance commands in a new, private workspace."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import stat
import subprocess
import sys
import tempfile
from time import time_ns

from codex_rc.instance import instance_locks
from codex_rc.platform import host, write_new_private_file

DB = "central.sqlite3"
PERSONAL = DB + ".personal.sqlite3"
MARKER = "rust-preview-v1"
KEY = "backup-key"
COMPANION = "rust-snapshot.json"
FILES = (DB, PERSONAL, "manifest.json", "key-envelope", COMPANION)
SCHEMA = 25
BUILD_PROFILES = ("build", "package", "update")
RUST_OS = {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}
RUST_ARCH = {"x86_64": "x86_64", "amd64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}


class Rejected(Exception):
    """Only constant diagnostics may be displayed outside the private workspace."""


def require(condition, message):
    if not condition:
        raise Rejected(message)


def unique_pairs(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON field")
    return result


def parse(data):
    value = json.loads(data.decode("utf-8"), object_pairs_hook=unique_pairs)
    require(type(value) is dict, "expected a JSON object")
    return value


def validate_path(path):
    """Lexical checks precede any file access, including Windows drive lookup."""
    require(path.is_absolute() and ".." not in path.parts, "use absolute local paths")
    if isinstance(path, PureWindowsPath):
        require(re.fullmatch("[a-zA-Z]:", path.drive), "select a local drive")
        for part in path.parts[1:]:
            require(
                not re.search(r'[\x00-\x1f<>:"|?*]|[ .]$', part)
                and not re.fullmatch(
                    r"CON|CONIN\$|CONOUT\$|PRN|AUX|NUL|(?:COM|LPT)[0-9¹²³]",
                    part.partition(".")[0].rstrip().upper(),
                ),
                "ambiguous Windows path",
            )
    else:
        require(
            path.anchor == "/" and not any(path.is_relative_to(p) for p in ("/tmp", "/private/tmp")),
            "select a private local path",
        )


def local_path(path):
    require(not path.anchor or path.is_absolute(), "ambiguous drive-relative path")
    require(".." not in path.parts, "parent traversal")
    path = path.absolute()
    validate_path(path)
    # macOS places user temporary directories under the system /var alias.
    # Do not resolve any user-controlled symlinks along the remainder.
    if sys.platform == "darwin" and path.is_relative_to("/var") and Path("/var").is_symlink():
        require(os.readlink("/var") in ("private/var", "/private/var"), "unexpected system alias")
        path = Path("/private") / path.relative_to("/")
    return path


def unlinked(directory):
    for parent in (*reversed(directory.parents), directory):
        info = parent.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "linked directory",
        )


def private(directory):
    validate_path(directory)
    if os.name == "nt":
        # Reject mapped drives before walking any directory.
        host.validate_private_dir(directory)
    unlinked(directory)
    if os.name != "nt":
        host.validate_private_dir(directory)


def stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def read(path, limit):
    private(path.parent)
    with host.open_private_read(path) as stream:
        before = os.fstat(stream.fileno())
        require(before.st_nlink == 1 and 0 < before.st_size <= limit, "invalid private file")
        data = stream.read(before.st_size + 1)
        after = path.lstat()
        require(
            stamp(before) == stamp(os.fstat(stream.fileno())) == stamp(after)
            and after.st_nlink == 1
            and len(data) == before.st_size == after.st_size,
            "private input changed",
        )
        return data


@contextmanager
def sandbox():
    """Never fall back to a host home, service environment or default temp path."""
    host.require_unprivileged()
    base = Path(os.environ["TMPDIR"])
    require(base.is_absolute(), "use an absolute private TMPDIR")
    base = local_path(base)
    private(base)
    original = dict(os.environ)
    old_temp = tempfile.tempdir
    previous = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(dir=base, prefix="rc-transfer-") as name:
            root = Path(name)
            if os.name == "nt":
                # Create the actual working directory with the service's
                # protected user/SYSTEM ACL, independent of Python's parent ACL.
                root /= "rc-transfer-state"
                host.ensure_private_directory(root)
            private(root)
            env = {"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"}
            if os.name == "nt":
                env["SystemRoot"] = original["SYSTEMROOT"]
            for key in ("HOME", "TMPDIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
                host.ensure_private_directory(root / key)
                env[key] = str(root / key)
            env.update(TEMP=env["TMPDIR"], TMP=env["TMPDIR"], SQLITE_TMPDIR=env["TMPDIR"])
            env.update(USERPROFILE=env["HOME"], LOCALAPPDATA=env["XDG_CACHE_HOME"], APPDATA=env["HOME"])
            os.environ.clear()
            os.environ.update(env)
            tempfile.tempdir = env["TMPDIR"]
            yield root
    finally:
        tempfile.tempdir = old_temp
        os.environ.clear()
        os.environ.update(original)
        os.umask(previous)


@contextmanager
def native_lock(path):
    if not path.exists():
        write_new_private_file(path, b"")
    host.private_file(path)
    with path.open("r+b") as stream:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


@contextmanager
def writer(directory):
    """Hold both the legacy maintenance lock and the native Rust instance lock."""
    with instance_locks(directory / DB), native_lock(directory / "rust-server.lock"):
        yield


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Native:
    def __init__(self, binary, root, commit=None):
        self.binary = local_path(binary)
        self.root = root
        self.stamp = self.identity()
        self.sha = fingerprint(self.binary)
        version = self.execute("--version")
        require(
            version.returncode == 0
            and not version.stderr
            and re.fullmatch(rb"codex-rc [0-9]+\.[0-9]+\.[0-9]+\r?\n", version.stdout),
            "expected a Codex RC binary",
        )
        self.info = {
            "sha256": self.sha,
            "version": version.stdout.decode().strip().split()[1],
            "arch": platform.machine(),
        }
        if commit is not None:
            require(re.fullmatch("[0-9a-f]{40}", commit), "expected a full source commit")
            manifest = self.call("--package-info")
            require(
                manifest.get("commit") == manifest.get("rustCommit") == manifest.get("webCommit") == commit
                and manifest.get("version") == self.info["version"]
                and manifest.get("os") == RUST_OS[platform.system()]
                and manifest.get("arch") == RUST_ARCH.get(self.info["arch"].lower(), "")
                and manifest.get("buildProfile") in BUILD_PROFILES
                and manifest.get("schemaVersion") == SCHEMA
                and manifest.get("apiVersion") == 2
                and manifest.get("coreSessionsOnly") is True,
                "candidate does not match the selected build",
            )
            self.info.update(commit=commit, buildProfile=manifest["buildProfile"])

    def identity(self):
        if os.name == "nt":
            import win32con
            import win32file

            require(
                re.fullmatch("[a-zA-Z]:", self.binary.drive)
                and win32file.GetDriveType(self.binary.anchor) == win32con.DRIVE_FIXED,
                "select a local candidate",
            )
        unlinked(self.binary.parent)
        info = self.binary.lstat()
        require(
            stat.S_ISREG(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and os.access(self.binary, os.X_OK),
            "invalid candidate",
        )
        return stamp(info)

    def unchanged(self):
        require(self.identity() == self.stamp and fingerprint(self.binary) == self.sha, "binary changed")

    def execute(self, *args, terminal=None):
        require(self.identity() == self.stamp, "binary changed")
        result = subprocess.run(
            [self.binary, *args],
            cwd=self.root,
            env=dict(os.environ, CODEX_RC_INITIAL_PASSWORD_POLICY="random"),
            stdin=terminal if terminal is not None else subprocess.DEVNULL,
            stdout=terminal if terminal is not None else subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=45,
        )
        require(self.identity() == self.stamp, "binary changed")
        return result

    def initialize(self, state):
        require(state == self.root / "source" and not os.path.lexists(state), "expected a new source")
        if os.name == "nt":
            # Keep all console operations out of the caller's process.
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
            result = subprocess.run(
                [sys.executable, "-I", "-B", Path(__file__).with_name("windows_setup.py"), self.binary],
                cwd=self.root,
                env=dict(os.environ, CODEX_RC_INITIAL_PASSWORD_POLICY="random"),
                creationflags=subprocess.CREATE_NEW_CONSOLE,
                startupinfo=startup,
                timeout=50,
            )
        else:
            result = self.pty_setup(state)
        require(result.returncode == 0 and self.identity() == self.stamp, "native synthetic setup failed")
        private(state)
        for name in (DB, PERSONAL, "session-key", "vault-key", MARKER):
            host.private_file(state / name)

    def pty_setup(self, state):
        master, child = os.openpty()
        try:
            # Only a synthetic username enters the new PTY. The random password
            # is discarded with the terminal and is never parsed or logged.
            os.write(master, b"transfer-admin\n")
            return self.execute("init-admin", "--data-dir", state, terminal=child)
        finally:
            os.close(child)
            os.close(master)

    def call(self, command, *args, reject=False, conflict=False):
        result = self.execute(command, *args)
        if reject:
            require(
                result.returncode == 1 and not result.stdout and result.stderr,
                f"{command} did not reject the negative control",
            )
            return None
        require(
            result.returncode == int(conflict) and not result.stderr and len(result.stdout) <= 4096,
            f"unexpected {command} result",
        )
        return parse(result.stdout)

    def verify(self, archive, key):
        report = self.call("verify-backup", "--backup-dir", archive, "--recovery-key", key)
        personal = report.get("personalSchema")
        require(
            type(personal) is int
            and personal > 0
            and report == dict(format=1, schema=SCHEMA, personalSchema=personal, restoreVerified=True)
            and report["restoreVerified"] is True,
            "native backup verification failed",
        )
        return personal

    def backup(self, state):
        start = time_ns()
        result = self.call("backup", "--database", state / DB)
        name = result.get("backup")
        require(
            isinstance(name, str)
            and re.fullmatch("central-[1-9][0-9]{18}", name)
            and start <= int(name.removeprefix("central-")) <= time_ns()
            and result.get("restoreVerified") is True,
            "invalid native backup",
        )
        archive = state / "backups" / name
        private(archive)
        require({p.name for p in archive.iterdir()} == set(FILES), "incomplete native backup")
        self.verify(archive, state / KEY)
        return archive

    def inspect(self, state, expected):
        report = self.call("inspect-restore", "--restore-dir", state)
        require(report == {"authorization": expected}, "unexpected restore status")

    def restore(self, archive, key, state, *, reject=False):
        result = self.call(
            "stage-restore",
            "--backup-dir",
            archive,
            "--recovery-key",
            key,
            "--restore-dir",
            state,
            reject=reject,
        )
        if not reject:
            require(
                result.get("authorization") == "isolated"
                and result.get("personalCopied") is True
                and result.get("restoreVerified") is True
                and result.get("schema") == result.get("sourceSchema") == SCHEMA
                and result.get("dryRun") is False,
                "incomplete native restore",
            )
            self.inspect(state, "isolated")

    def reconcile(self, authority, staged, *, apply=False, **options):
        return self.call(
            "reconcile-restore",
            "--data-dir",
            authority,
            "--restore-dir",
            staged,
            *(["--apply"] if apply else []),
            **options,
        )
