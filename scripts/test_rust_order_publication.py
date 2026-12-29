"""P5-11 F21-133. Hold a two-target COMMIT while a second device watches the workbench."""

import asyncio
from contextlib import AsyncExitStack, closing
import json
import os
import sqlite3
import sys
from uuid import UUID

from rust_diff import check
from rust_fixture import success
from test_rust_order import pair, prepare, read_views, rearrange, revisions, rows
from test_rust_shared_reads import cancel
from test_rust_workspace_frames import count, first, main, ping, stream


# SQLite can share an existing SHARED lock between readers in one process.
# Use a separate process so the zero-timeout probe must take its own lock.
PROBE = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], uri=True, timeout=0)
try:
    rows = db.execute("SELECT revision FROM central_preferences").fetchall()
except sqlite3.OperationalError as exc:
    if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
        raise
    sys.exit(sqlite3.SQLITE_BUSY)
if rows:
    raise AssertionError("uncommitted preferences visible")
"""


async def pending(uri):
    # Match the relocated Python and SQLite libraries of the isolated builder.
    env = os.environ.copy()
    if sys.platform == "linux" and sys.base_prefix == "/opt/python":
        env["LD_LIBRARY_PATH"] = "/opt/python/lib:/opt/sqlite"
    proc = await asyncio.create_subprocess_exec(sys.executable, "-IBS", "-c", PROBE, uri, env=env)
    try:
        status = await proc.wait()
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    check(status in (0, sqlite3.SQLITE_BUSY), ("independent SQLite read", status))
    return status == sqlite3.SQLITE_BUSY


async def hold_commit(job, reader, uri, kind, released, check_proofs):
    # RESERVED still admits readers. With our SHARED lock, PENDING
    # excludes new readers but cannot yet become EXCLUSIVE.
    async with asyncio.timeout(5):
        while not await pending(uri):
            check(not job.done(), "PATCH finished without reaching PENDING")
    check(not job.done(), "COMMIT must be in flight")
    check_proofs()
    if kind == "exhaust":
        response = await asyncio.wait_for(job, 8)
        check(response.status_code == 503, ("central COMMIT failure", response.status_code))
        error = response.json()
        check(
            set(error) == {"code", "detail", "requestId"}
            and error["code"] == "HTTP_503"
            and error["detail"] == "Codex RC 数据服务暂不可用。"
            and UUID(error["requestId"]).version == 4,
            ("central database error", error.get("code")),
        )
    else:
        if kind == "cancel":
            await cancel(job)
        # Allow the client close and two 100 ms feed coalescing windows
        # while still blocked. Only SQLITE_BUSY establishes the gate.
        await asyncio.sleep(0.25)
        check(await pending(uri), "COMMIT no longer pending before unlock")
        check(job.cancelled() if kind == "cancel" else not job.done(), "HTTP wait state")
    check(
        reader.in_transaction and not reader.execute("SELECT * FROM central_preferences").fetchall(),
        "original snapshot until unlock",
    )
    reader.rollback()
    released.set()


async def write(c, hosts, central, body, kind, released, scans):
    uri = central.as_uri() + "?mode=ro"
    left, right = hosts
    thread = left.threads[0]
    with closing(sqlite3.connect(uri, uri=True, timeout=0)) as reader:
        check(reader.execute("PRAGMA journal_mode").fetchone() == ("delete",), "rollback journal")
        async with asyncio.TaskGroup() as tasks, AsyncExitStack() as gate:
            async with asyncio.timeout(8):
                # The initial workbench frame can precede discovery. With no
                # loaded threads this is the last native read of each scan.
                check(not left.loaded and not right.loaded, "empty discovery fixtures")
                while any(len(h.calls("thread/loaded/list")) <= n for h, n in zip(hosts, scans, strict=True)):
                    await asyncio.sleep(0.01)

                # Order is right, left. A cache miss can read the account
                # before the lookup, so first stop the last directory reply.
                starts = [len(h.frames) for h in hosts]
                request = c.patch("session-order", json=body)
                (job,) = await gate.enter_async_context(left.hold("thread/list", [request]))
                check(all(h.lookups == [(False, [thread])] for h in hosts), "both catalogs checked")
                check(len(left.held) == 1 and not job.done(), "one outstanding directory reply")
                for index, (host, start) in enumerate(zip(hosts, starts, strict=True)):
                    methods = [frame.get("method") for frame in host.frames[start:]]
                    check(
                        methods in (["thread/list"], ["account/read", "thread/list"]),
                        ("order directory reads", index, methods),
                    )
                offsets = [len(h.frames) for h in hosts]
                left.pause = "account/read"
                wire, reply = left.held.pop()
                await wire.send(reply)
                while not left.held:
                    check(not job.done(), "PATCH finished before final account proof")
                    await asyncio.sleep(0.01)

            def check_proofs():
                # Keep the full trace. A competing scan or another proof must
                # not pass as the two fresh reads that admitted this COMMIT.
                for index, (host, start) in enumerate(zip(hosts, offsets, strict=True)):
                    methods = [frame.get("method") for frame in host.frames[start:]]
                    check(methods == ["account/read"], ("final account proof", index, methods))

            check_proofs()
            reader.execute("BEGIN")
            check(not reader.execute("SELECT * FROM central_preferences").fetchall(), "fresh pair")
            check(not await pending(uri), "second reader admitted before COMMIT")
            check(len(left.held) == 1 and not job.done(), "one outstanding final account reply")
            check_proofs()
            # Exit the gate before joining the task group so only the final
            # left reply is released while the SQLite reader is still active.
            tasks.create_task(hold_commit(job, reader, uri, kind, released, check_proofs))
    return None if kind == "cancel" else job.result()


def counters(targets, views):
    check(set(targets) == {v["targetId"] for v in views}, "both targets remain online")
    result = []
    for view in views:
        row = targets[view["targetId"]]
        check(set(row) == {"epoch", "revision", "catalogRevision", "preferencesRevision"}, "versions only")
        check(row["epoch"] == view["epoch"], "same connection generation")
        check(type(row["preferencesRevision"]) is int, "integer preference counter")
        result.append(row["preferencesRevision"])
    return result


async def record(ws, views, events, released, published, expected, central):
    while True:
        frame = json.loads(await ws.recv())
        if frame["type"] == "workbench.pong":
            check(frame == dict(type="workbench.pong", schemaVersion=2, sequence=1), "peer acknowledged")
            return
        check(frame["type"] == "targets.changed" and frame["schemaVersion"] == 2, "target versions")
        check(set(frame) <= {"type", "schemaVersion", "targets", "transcriptRecoveryV1"}, "metadata only")
        latest = counters(frame["targets"], views)
        previous = events[-1][1]
        events.append(("unlocked" if released.is_set() else "locked", latest))
        check(released.is_set() or latest == [0, 0], ("published before COMMIT", events))
        check(latest in ([0, 0], [1, 1]), ("partial two-target publication", events))
        check(
            all(old <= new <= end for old, new, end in zip(previous, latest, expected, strict=True)),
            ("unexpected preference publication", events),
        )
        if latest == [1, 1] and not published.is_set():
            # Unlock only allows COMMIT to proceed. The first notice must
            # already correspond to both durable rows, without waiting on SQL.
            with closing(sqlite3.connect(central.as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
                committed = db.execute(
                    "SELECT target_id, account_scope, revision FROM central_preferences ORDER BY target_id"
                ).fetchall()
            check(
                committed == sorted((v["targetId"], v["scope"], v["revision"] + 1) for v in views),
                "both revisions committed at first publication",
            )
            published.set()


def publication(kind):
    async def run(root, binary, dist, port):
        async with pair(root, binary, dist, port) as (c, peer, left, right, central, state):
            views, _ = await prepare(c, peer, left, right)
            thread = left.threads[0]
            body = rearrange(views, thread, reverse=True)
            views.reverse()
            check([v["revision"] for v in views] == [0, 0], "new preferences")
            saved = [
                view
                | dict(
                    revision=1,
                    manualRanks=item["positions"],
                    data=view["data"] | dict(manualOrder=[thread]),
                )
                for view, item in zip(views, body["targets"], strict=True)
            ]
            failed = kind == "exhaust"
            expected = [0, 0] if failed else [1, 1]
            released, published = asyncio.Event(), asyncio.Event()
            hosts = (left, right)
            # Rust also scans on enrollment. Its first-snapshot wait is bounded,
            # so even a late enrollment scan cannot count as the workbench scan.
            scans = [max(len(h.calls("thread/loaded/list")), int(binary is not None)) for h in hosts]
            async with stream(peer, state) as ws, asyncio.TaskGroup() as tasks:
                events = [("initial", counters(await first(ws), views))]
                check(events[0][1] == [0, 0], "fresh peer counters")
                listener = tasks.create_task(
                    record(ws, views, events, released, published, expected, central)
                )
                response = await write(c, hosts, central, body, kind, released, scans)
                if kind == "release":
                    check(response.status_code == 200, ("order after unlock", response.status_code))
                    check(success(response) == saved, "complete reversed receipt")
                missed = False
                if not failed:
                    # No ping, GET or new subscription may trigger the initial publication.
                    try:
                        await asyncio.wait_for(published.wait(), 5)
                    except TimeoutError:
                        # Still collect the durable result and fresh counters for the failure report.
                        missed = True
                stored = rows(central)
                check(len(stored) == (0 if failed else 2), "both rows or neither")
                check(await read_views(peer, views) == (views if failed else saved), "peer readback")
                await ws.send(ping(1))
                await asyncio.wait_for(listener, 5)
            await count(peer, 0)
            final = await revisions(peer, state, views)
            status = response.status_code if response is not None else "cancelled"
            print("PENDING HTTP", status, "rows", len(stored), "peer events", events, "fresh", final)
            check(not missed, ("missing publication within 5s of unlock", len(stored), events, final))
            check(events[-1][1] == expected, ("existing peer counters", events))
            check(final == expected, ("fresh counters", final))
            check(rows(central) == stored, "no delayed write or replay")
            for host in (left, right):
                check(host.lookups == [(False, [thread])], "one order lookup per target")
                check(not host.calls("thread/resume") and not host.calls("turn/start"), "no native work")

    return run


if __name__ == "__main__":
    main(__doc__, {kind: publication(kind) for kind in ("release", "exhaust", "cancel")})
