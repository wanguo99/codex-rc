"""P5-10. Cross-target ordering through a short or persistent personal database lock."""

import asyncio
from contextlib import closing
import sqlite3
from uuid import UUID

from rust_diff import check
from rust_fixture import success
from test_rust_order import pair, prepare, read_views, revisions, rows
from test_rust_preference_wait import busy, close_events
from test_rust_workspace_frames import main


def order_wait(release):
    async def run(root, binary, dist, port):
        async with pair(root, binary, dist, port) as (c, peer, left, right, central, state):
            views, body = await prepare(c, peer, left, right)
            success(await c.get("appearance"))
            baseline = await revisions(peer, state, views)
            before = rows(central)
            check(not before and [v["revision"] for v in views] == [0, 0], "fresh pair")
            hosts = left, right
            counts = [len(h.calls("account/read")) for h in hosts]
            catalogs = [len(h.calls("thread/list")) for h in hosts]

            def proofs(attempt):
                actual = [len(h.calls("account/read")) - n for h, n in zip(hosts, counts, strict=True)]
                check(actual == [attempt, attempt], ("fresh proofs per target", attempt, actual))

            personal = central.with_name(central.name + ".personal.sqlite3")
            with (
                closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as blocker,
                closing(sqlite3.connect(central.as_uri() + "?mode=rw", uri=True, timeout=0)) as writer,
            ):
                blocker.execute("BEGIN EXCLUSIVE")
                with close_events(personal) as fd:
                    async with asyncio.TaskGroup() as tasks:
                        job = tasks.create_task(c.patch("session-order", json=body))
                        await busy(fd, job, binary)
                        proofs(1)
                        await busy(fd, job, binary)
                        # Stay locked past the old 25 + 50 ms budget, inside
                        # the second 200 ms backoff. No HTTP startup time counts.
                        await asyncio.sleep(0.1)
                        proofs(2)
                        writer.execute("BEGIN IMMEDIATE")
                        check(rows(central) == before, "no speculative preferences")
                        writer.rollback()
                        check(not job.done(), "still waiting with the central writer released")
                        if release:
                            blocker.rollback()
                response = job.result()
                proofs(3)
                if not release:
                    check(blocker.in_transaction and rows(central) == before, "exhausted under lock")
                    blocker.rollback()

            thread = left.threads[0]
            for host, initial in zip(hosts, catalogs, strict=True):
                check(len(host.calls("thread/list")) == initial + 1, "one catalog read per target")
                check(host.lookups == [(False, [thread])], "only the selected non-archived thread")
            check(not any(h.calls("thread/resume") or h.calls("turn/start") for h in hosts), "no loading")
            if release:
                check(response.status_code == 200, ("order after unlock", response.status_code))
                saved = success(response)
                check(len(rows(central)) == 2, "exactly two committed rows")
                for old, item, new in zip(views, body["targets"], saved, strict=True):
                    expected = old | dict(
                        revision=old["revision"] + 1,
                        manualRanks=item["positions"],
                        data=old["data"] | dict(manualOrder=[thread]),
                    )
                    check(new == expected, "one revision with the requested rank and original scope")
                check(await read_views(peer, views) == saved, "peer sees the whole order")
                check(await revisions(peer, state, views) == [n + 1 for n in baseline], "one notice each")
            else:
                check(response.status_code == 503, ("busy exhaustion", response.status_code))
                error = response.json()
                check(
                    set(error) == {"code", "detail", "requestId"}
                    and error["code"] == "HTTP_503"
                    and error["detail"] == "个人数据暂时不可用。"
                    and UUID(error["requestId"]).version == 4,
                    ("personal store busy", error.get("code")),
                )
                check(await read_views(peer, views) == views, "peer sees neither change")
                check(await revisions(peer, state, views) == baseline, "no preference notifications")
                check(rows(central) == before, "no delayed write after unlock")

    return run


if __name__ == "__main__":
    main(__doc__, dict(release=order_wait(True), exhaust=order_wait(False)))
