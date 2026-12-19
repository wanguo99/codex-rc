"""Private, single-slot mailbox between the Web process and the independent updater."""

import json
import os
import tempfile
from contextlib import contextmanager
from time import time

ACTIVE = {"queued", "checking", "downloading", "verifying", "switching"}


def read(directory, name):
    path = directory / name
    if not path.is_file() or path.is_symlink():
        return {}
    return json.loads(path.read_bytes())


def policy(directory):
    try:
        for path in (directory, directory / "policy.json"):
            if path.is_symlink() or path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o077:
                return {}
        value = read(directory, "policy.json")
        if isinstance(value.get("admins"), list) and value.get("channel") in ("stable", "preview"):
            return value
    except (OSError, ValueError, AttributeError):
        pass
    return {}


def write(directory, name, data):
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
        tmp.write(json.dumps(data).encode())
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, directory / name)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def locked(directory):
    import fcntl

    with (directory / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def view(directory):
    cache = read(directory, "cache.json")
    job = read(directory, "job.json")
    return dict(
        latest=cache.get("latest"),
        checkedAt=cache.get("checkedAt"),
        installable=bool(cache.get("installable")),
        state=job.get("state", "idle"),
        operationId=job.get("id"),
        channel=policy(directory)["channel"],
        error=job.get("error") or cache.get("error"),
        currentCommit=cache.get("currentCommit"),
    )


def enqueue(directory, identity, action, target, operation):
    from dataclasses import asdict

    with locked(directory):
        job = read(directory, "job.json")
        if job.get("id") == operation:
            if job["identity"]["user_id"] != identity.user_id or (action, target) != (
                job["action"],
                job["target"],
            ):
                raise ValueError
            return view(directory)
        if job.get("state") in ACTIVE or (
            action == job.get("action") and time() - job.get("submitted", 0) < 15
        ):
            raise BlockingIOError
        status = view(directory)
        if action == "install":
            if not target or not status["installable"] or status["latest"] != target:
                raise ValueError
        elif target is not None:
            raise ValueError
        write(
            directory,
            "job.json",
            dict(
                id=operation,
                action=action,
                target=target,
                identity=asdict(identity),
                submitted=time(),
                state="queued",
            ),
        )
        return view(directory)
