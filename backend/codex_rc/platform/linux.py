"""Linux host operations for private state, directory locks, and listeners."""

import fcntl
import os
import socket
import stat
from contextlib import ExitStack, contextmanager
from pathlib import Path


def default_state_directory() -> Path:
    return Path.home() / ".config/codex-rc/central"


def require_unprivileged():
    if os.geteuid() == 0:
        raise ValueError("Central deployment must use an unprivileged user.")


def ensure_private_directory(path: Path, *, parents=False, exist_ok=False) -> None:
    path.mkdir(mode=0o700, parents=parents, exist_ok=exist_ok)
    validate_private_dir(path)


def validate_private_dir(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError(
            "Central configuration directory must be private (0700) and owned by the service user."
        )


def _validate_private_file(info):
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Central private file must be owned by the service user and mode 0600.")


def private_file(path: Path) -> None:
    _validate_private_file(path.lstat())


@contextmanager
def open_private_read(path: Path):
    private_file(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        _validate_private_file(os.fstat(fd))
        with os.fdopen(fd, "rb", closefd=False) as stream:
            yield stream
    finally:
        os.close(fd)


def create_private_exclusive(path: Path):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    return os.fdopen(fd, "wb")


def sync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish_new_private_file(staged: Path, destination: Path) -> None:
    os.link(staged, destination, follow_symlinks=False)
    staged.unlink()
    sync_directory(destination.parent)


def replace_private_file(staged: Path, destination: Path) -> None:
    private_file(staged)
    private_file(destination)
    os.replace(staged, destination)
    sync_directory(destination.parent)


def publish_private_directory(staged: Path, destination: Path) -> None:
    sync_directory(staged)
    # Reserve the name without replacing any existing destination. The private
    # empty directory then acts as the target for the atomic rename.
    destination.mkdir(mode=0o700)
    try:
        staged.rename(destination)
    except BaseException:
        destination.rmdir()
        raise
    sync_directory(destination.parent)


@contextmanager
def lock_state_directories(*directories: Path):
    with ExitStack() as stack:
        inodes = set()
        for directory in sorted({path.resolve(strict=True) for path in directories}):
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            inode = (info.st_dev, info.st_ino)
            if inode in inodes:
                continue
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Another Codex RC instance is using this private state directory.") from None
            inodes.add(inode)
        yield


@contextmanager
def bind_listeners(hosts: tuple[str, ...], port: int, backlog: int):
    with ExitStack() as stack:
        listeners = []
        for host in hosts:
            listener = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                listener.bind((host, port))
                listener.listen(backlog)
            except OSError as exc:
                raise OSError(f"Cannot listen on {host}:{port}: {exc.strerror}") from exc
            listener.setblocking(False)
            listeners.append(listener)
        yield listeners
