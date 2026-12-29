"""P5-05. Intervene after the first busy personal check, before retry, on Linux."""

import asyncio
from contextlib import closing, contextmanager
import ctypes
import os
import sqlite3
import struct

from rust_diff import check
from rust_fixture import ENROLL, success
from test_rust_order import version
from test_rust_preferences import Directory
from test_rust_workspace_frames import main, profile


@contextmanager
def close_events(personal):
    # Watch the synthetic DB only. No service instrumentation or replacement
    # of either backend's SQLite implementation is needed.
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    check(fd >= 0, "inotify")
    try:
        check(libc.inotify_add_watch(fd, os.fsencode(personal), 8 | 16 | 32) >= 0, "watch open and close")
        yield fd
    finally:
        os.close(fd)


async def busy(fd, work, binary):
    # Python opens and closes a separate descriptor to verify permissions
    # before SQLite opens the file. Include IN_OPEN so adjacent IN_CLOSE_WRITE
    # records cannot coalesce. A file watch returns no variable-length names.
    remaining = 1 if binary else 2
    async with asyncio.timeout(4):
        while remaining:
            check(not work.done(), "first attempt blocked")
            try:
                for _, mask, _, size in struct.iter_unpack("iIII", os.read(fd, 4096)):
                    check(not size and mask in (8, 16, 32), "unexpected file event")
                    if mask & (8 | 16):
                        remaining -= 1
                        check(remaining >= 0, "extra personal check")
            except BlockingIOError:
                await asyncio.sleep(0.001)


def race(kind):
    async def run(root, binary, dist, port):
        async with Directory(root).listen() as h, profile(root, binary, dist, port) as (c, _, _, _, central):
            target = success(await c.post(ENROLL, json=h.enrollment(False)))["targetId"]
            path = f"targets/{target}/preferences"
            v = success(await c.get(path))
            owner = success(await c.get("auth/session"))
            success(await c.get("appearance"))
            key = target, owner["workspace"]["id"], owner["user"]["id"], v["scope"]
            thread = h.threads[0]
            personal = central.with_name(central.name + ".personal.sqlite3")
            with (
                closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db,
                closing(sqlite3.connect(central.as_uri() + "?mode=rw", uri=True)) as auth,
            ):
                db.execute("BEGIN EXCLUSIVE")
                with close_events(personal) as fd:
                    h.lookups.clear()
                    n = len(h.calls("account/read"))
                    async with asyncio.TaskGroup() as group:
                        change = dict(**version(v), data=dict(pins=[thread]))
                        job = group.create_task(c.patch(path, json=change))
                        await busy(fd, job, binary)
                        check(len(h.calls("account/read")) > n, "first proof before busy check")
                        with auth:
                            if kind == "marker":
                                db.execute(
                                    "INSERT INTO thread_deletions VALUES (?,?,?,?,?,?,0)",
                                    (target, v["scope"], thread, key[1], key[2], v["epoch"]),
                                )
                            elif kind == "logout":
                                changed = auth.execute(
                                    "DELETE FROM web_sessions WHERE device_id=?", (c.headers["X-RC-Device"],)
                                )
                                check(changed.rowcount == 1, "retired synthetic login")
                            elif kind == "revision":
                                auth.execute("INSERT INTO central_preferences VALUES (?,?,?,?,1,'{}')", key)
                            else:
                                h.account = "changed-account"
                        db.commit()
                    if kind in ("logout", "revision"):
                        try:
                            os.read(fd, 4096)
                        except BlockingIOError:
                            pass
                        else:
                            raise AssertionError("personal DB reopened after conflict")
                status = job.result().status_code
                check(status == (403 if kind == "logout" else 409), ("stale permission", kind, status))
                check(len(h.lookups) == 2, "no membership replay")
                check(
                    auth.execute("SELECT revision,data FROM central_preferences").fetchall()
                    == ([(1, "{}")] if kind == "revision" else []),
                    "no stale write",
                )

    return run


if __name__ == "__main__":
    main(__doc__, {k: race(k) for k in ("marker", "logout", "account", "revision")})
