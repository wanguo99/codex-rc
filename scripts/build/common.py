"""Paths, artifact receipts and process handling shared by individual Devtool tasks."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def key(*values):
    data = json.dumps(values, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def read(path):
    require(not path.is_symlink() and path.is_file(), f"Missing regular file: {path.name}")
    return json.loads(path.read_bytes())


def write(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        json.dump(record, stream, indent=2, sort_keys=True, ensure_ascii=False)
        stream.write("\n")
    os.replace(stream.name, path)


def git(root, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", root, *args],
        env=os.environ | {"GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"},
    )


def private(path):
    require(path.is_absolute() and path == path.resolve(), f"Unsafe directory: {path.name}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(
        path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o022,
        f"Expected owned directory without shared writes: {path.name}",
    )
    return path


@contextmanager
def locked(root):
    """Lock an owned directory rather than a file which could be replaced."""
    fd = os.open(private(root), os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield root
    finally:
        os.close(fd)


def fresh(path):
    require(path == path.resolve(), f"Unsafe output: {path.name}")
    if path.exists():
        shutil.rmtree(path)
    return private(path)


class Task:
    def __init__(self):
        self.root = Path(os.environ["SOURCE_DIR"])
        self.frontend = os.environ["RC_FRONTEND"]
        # A backend branch can explicitly keep its native rust/ checkout. Use one
        # logical name for profiles, evidence and locks across both directory layouts.
        self.backend_dir = os.environ["RC_BACKEND"]
        self.backend = "rust-backend" if self.backend_dir == "rust" else self.backend_dir
        require(
            self.frontend in ("frontend", "rust-frontend") and self.backend in ("backend", "rust-backend"),
            "Unsupported RC implementation",
        )
        self.rust = self.backend == "rust-backend"
        self.profile = (
            "config-"
            + (self.backend if self.rust else "origin-backend")
            + "-"
            + (self.frontend if self.frontend == "rust-frontend" else "origin-frontend")
        )
        self.output = self.root / "output" / self.profile
        self.build = Path(os.environ["BUILD_DIR"])
        self.name = self.build.name
        require(
            self.output == Path(os.environ["DEVTOOL_OUTPUT_ROOT"])
            and self.root / "configs/build" / (self.profile + ".toml") == Path(os.environ["DEVTOOL_CONFIG"]),
            "Configuration name and selected implementations disagree",
        )
        require(
            self.build.parent == self.output / "build"
            and re.fullmatch("[a-z][a-z-]*", self.name)
            and self.build.resolve() == self.build,
            "Invalid task directory",
        )
        self.check = self.output / "build/check"
        self.src = self.check / "src"
        self.result = self.build / "publish"
        self.target = self.output / "target"
        self.cache = self.root / ".local/build-cache"
        self.downloads = self.root / ".local/builder/downloads"
        self.offline = os.environ.get("OFFLINE", "0") == "1"

    def load(self):
        from .snapshot import verify_frozen

        require(Path.cwd() == self.src == self.src.resolve(), "Use the frozen checkout")
        self.data = read(self.check / "inputs.json")
        require(self.data["profile"] == self.profile, "Wrong snapshot profile")
        require(self.data.get("backendDirectory") == self.backend_dir, "Wrong backend directory for snapshot")
        require(
            re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}", self.data["run"])
            and re.fullmatch("[a-f0-9]{40}", self.data["commit"])
            and re.fullmatch("[a-f0-9]{64}", self.data["snapshot"])
            and type(self.data["dirty"]) is bool,
            "Invalid snapshot identity",
        )
        self.run = self.data["run"]
        self.commit = self.data["commit"]
        self.reports = self.root / ".local/acceptance" / self.run / self.profile
        require(
            self.reports == self.reports.resolve() and read(self.reports / "inputs.json") == self.data,
            "Snapshot receipt mismatch",
        )
        verify_frozen(self.src, self.commit, self.data["snapshot"])
        return self

    def record(self, **fields):
        return {
            "run": self.run,
            "profile": self.profile,
            "commit": self.commit,
            "snapshot": self.data["snapshot"],
            "dirty": self.data["dirty"],
            **fields,
        }

    def current(self, file):
        record = read(file)
        require(
            all(record.get(k) == v for k, v in self.record().items()),
            f"Output is not from the active snapshot: {file.name}",
        )
        return record


def main(action):
    os.umask(0o077)
    try:
        action()
    except subprocess.CalledProcessError as exc:
        print(f"Build command failed with status {exc.returncode}", file=sys.stderr)
        raise SystemExit(exc.returncode if exc.returncode > 0 else 128 - exc.returncode) from None
    except (KeyError, ValueError, OSError) as exc:
        raise SystemExit(f"Build rejected: {exc}") from None
