"""Hold a Linux advisory lock on each private state directory for the service lifetime."""

from contextlib import ExitStack, contextmanager
import fcntl
import os
from pathlib import Path


@contextmanager
def instance_locks(*databases: Path):
    with ExitStack() as stack:
        inodes = set()
        for directory in sorted({db.parent.resolve(strict=True) for db in databases}):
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
