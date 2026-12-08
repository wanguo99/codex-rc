"""Hold a Linux advisory lock on each private state directory for the service lifetime."""

from pathlib import Path

from .platform import host


def instance_locks(*databases: Path):
    return host.lock_state_directories(*(database.parent for database in databases))
