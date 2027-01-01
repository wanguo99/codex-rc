"""P5-10 F21-132. A second target changes while a two-target order waits for the personal DB."""

import asyncio
from contextlib import closing
from select import select
import sqlite3

from rust_diff import check
from rust_fixture import success
from test_rust_order import pair, prepare, read_views, rearrange, revisions, rows, version
from test_rust_preference_wait import busy, close_events
from test_rust_workspace_frames import count, main


async def mark_seen(peer, view, thread):
    # This ID is already ranked. A real second device can change its read mark
    # without another catalog lookup or access to the locked personal DB.
    data = view["data"] | dict(seen={thread: "a" * 24})
    path = f"targets/{view['targetId']}/preferences"
    saved = success(await peer.patch(path, json=dict(**version(view), data=data)))
    check(saved == view | dict(revision=view["revision"] + 1, data=data), "peer kept the original rank")
    return saved


def mark_deleted(db, owner, view, thread):
    # No native deletion event. Only a fresh personal-store check can find it.
    marker = (
        view["targetId"],
        view["scope"],
        thread,
        owner["workspace"]["id"],
        owner["user"]["id"],
        view["epoch"],
        0,
    )
    db.execute("INSERT INTO thread_deletions VALUES(?,?,?,?,?,?,?)", marker)
    return marker


def race(kind):
    async def run(root, binary, dist, port):
        async with pair(root, binary, dist, port) as (c, peer, left, right, central, state):
            hosts = left, right
            initial, _ = await prepare(c, peer, left, right)
            thread = left.threads[0]
            # Seed opposite ranks for the same raw ID. Keep the contested
            # target last in the new request so the first row could leak.
            seed = rearrange(initial, thread, reverse=True)
            views = success(await c.patch("session-order", json=seed))[::-1]
            check([v["manualRanks"] for v in views] == [{thread: 1}, {thread: 0}], "initial order")
            body = rearrange(views, thread)
            owner = success(await c.get("auth/session"))
            # Opening a workbench can start discovery on both targets. Sample
            # its counters outside the RPC measurement and inspect SQL inside.
            notices = await revisions(peer, state, views)
            await count(peer, 0)
            expected = rows(central)
            personal = central.with_name(central.name + ".personal.sqlite3")
            for host in hosts:
                host.lookups.clear()
            catalogs = [len(h.calls("thread/list")) for h in hosts]
            accounts = [len(h.calls("account/read")) for h in hosts]

            def proofs(first, second):
                actual = [len(h.calls("account/read")) - n for h, n in zip(hosts, accounts, strict=True)]
                check(actual == [first, second], ("account/read", actual, "expected", first, second))

            # Exercise both retry boundaries. Only the peer's successful
            # preference PATCH needs one additional proof on the second target.
            blocked = 1 if kind == "revision" else 2
            peer_writes = int(kind == "revision")
            with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db:
                db.execute("BEGIN EXCLUSIVE")
                with close_events(personal) as fd:
                    async with asyncio.TaskGroup() as tasks:
                        job = tasks.create_task(c.patch("session-order", json=body))
                        for attempt in range(1, blocked + 1):
                            await busy(fd, job, binary)
                            proofs(attempt, attempt)
                            check(rows(central) == expected, "no speculative write")
                        # Hold the first reply of the retry, so the peer never
                        # has to win a race against a fixed sleep interval.
                        async with left.hold("account/read", [asyncio.wait_for(job, 8)]):
                            proofs(blocked + 1, blocked)
                            second = views[1]
                            if kind == "revision":
                                views[1] = await mark_seen(peer, second, thread)
                                notices[1] += 1
                                saved = rows(central)
                                check(
                                    len(saved) == len(expected) == 2
                                    and [r[0] for r in set(saved) - set(expected)] == [second["targetId"]],
                                    "only the peer's target changed",
                                )
                                expected = saved
                                conflict = "HTTP_409", "其他设备已更新偏好，请刷新后重试。"
                            else:
                                marker = mark_deleted(db, owner, second, thread)
                                conflict = "STALE_SCOPE", "会话已删除，请刷新。"
                            db.commit()
                            check(rows(central) == expected, "only committed rows before retry")
                            proofs(blocked + 1, blocked + peer_writes)
                            check(not job.done(), "intervention preceded retry commit")
                            check(not select([fd], [], [], 0)[0], "unexpected personal access while held")
                    # Report whether the backend opens the personal DB before
                    # rejecting a stale revision, separately from native reads.
                    reopened = bool(select([fd], [], [], 0)[0])
                if kind == "marker":
                    check(reopened, "deletion rechecked on final attempt")
                    check(db.execute("SELECT * FROM thread_deletions").fetchall() == [marker], "marker kept")

            response = job.result()
            check(response.status_code == 409, (kind, response.status_code))
            error = response.json()
            check((error.get("code"), error.get("detail")) == conflict, (kind, error.get("code")))
            proofs(blocked + 1, blocked + 1 + peer_writes)
            check(rows(central) == expected, "rejected order changed stored preferences")
            for host, total in zip(hosts, catalogs, strict=True):
                check(host.lookups == [(False, [thread])], "one non-archived lookup per target")
                check(len(host.calls("thread/list")) == total + 1, "no extra directory reads")
                check(not host.calls("thread/resume") and not host.calls("turn/start"), "no native work")
            check(await read_views(c, views) == views, "original device sees only committed changes")
            check(await read_views(peer, views) == views, "peer sees only committed changes")
            check(await revisions(peer, state, views) == notices, "only the winning write published")
            print("HTTP 409", error["code"], "personal reopened", reopened, "thread/list [1, 1]")

    return run


if __name__ == "__main__":
    main(__doc__, {kind: race(kind) for kind in ("revision", "marker")})
