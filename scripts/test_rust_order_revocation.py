"""P5-10 / F21-132. Lose one target between a busy personal check and the order retry."""

import asyncio
from contextlib import closing
import json
import sqlite3

from rust_diff import check
from rust_fixture import success
from test_rust_order import pair, prepare, read_views, revisions, rows
from test_rust_preference_wait import busy, close_events
from test_rust_workspace_frames import count, first, main, ping, stream


def revoke(db, target):
    # Mirror the two state changes of registry.revoke in the disposable DB.
    binding = db.execute("UPDATE approved_bindings SET enabled=0 WHERE target_id=? AND enabled=1", (target,))
    disabled = db.execute("UPDATE targets SET status='disabled' WHERE id=?", (target,))
    check(binding.rowcount == disabled.rowcount == 1, "only the second binding revoked")


async def order_while_busy(c, hosts, central, body, binary, kind):
    personal = central.with_name(central.name + ".personal.sqlite3")
    target = body["targets"][1]["targetId"]
    thread = hosts[0].threads[0]
    before = {method: [len(h.calls(method)) for h in hosts] for method in ("account/read", "thread/list")}

    def delta(method):
        return [len(h.calls(method)) - n for h, n in zip(hosts, before[method], strict=True)]

    with (
        closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as blocker,
        closing(sqlite3.connect(central.as_uri() + "?mode=rw", uri=True, timeout=1)) as auth,
    ):
        blocker.execute("BEGIN EXCLUSIVE")
        with close_events(personal) as fd:
            async with asyncio.TaskGroup() as tasks:
                job = tasks.create_task(c.patch("session-order", json=body))
                await busy(fd, job, binary)
                # The failed check must relinquish the central writer before
                # the retry. Keep the personal lock until the change commits.
                with auth:
                    auth.execute("BEGIN IMMEDIATE")
                    check(not job.done() and not rows(central), "no early order")
                    check(delta("account/read") == [1, 1], "both first proofs")
                    check(all(h.lookups == [(False, [thread])] for h in hosts), "both directories")
                    if kind == "revoke":
                        revoke(auth, target)
                    else:
                        hosts[1].account = "changed-synthetic-account"
                blocker.rollback()

    response = job.result()
    check(not rows(central), "neither target persisted")
    error = response.json() if response.is_error else {}
    actual = response.status_code, error.get("code"), error.get("detail")
    expected = (
        (404, "HTTP_404", "运行环境或登记记录不可用。")
        if kind == "revoke"
        else (409, "STALE_SCOPE", "账户作用域已变化。")
    )
    check(actual == expected, (kind, "order refusal", actual[:2]))
    probes = delta("account/read")
    reads = delta("thread/list")
    check(probes == ([2, 1] if kind == "revoke" else [2, 2]), (kind, "retry proofs", probes))
    check(reads == [1, 1], (kind, "directory reads", reads))
    print("HTTP", *actual[:2], "account/read", probes, "thread/list", reads)


async def check_notices(ws, baseline, visible):
    # A pong can precede the coalesced removal. Check every published counter
    # until the peer has both acknowledged the ping and seen the final map.
    expected = {v["targetId"] for v in visible}
    current = baseline
    acknowledged = False
    await ws.send(ping(1))
    async with asyncio.timeout(5):
        while not acknowledged or set(current) != expected:
            frame = json.loads(await ws.recv())
            if frame["type"] == "workbench.pong":
                check(frame["sequence"] == 1, "peer acknowledged")
                acknowledged = True
                continue
            check(frame["type"] == "targets.changed", "workbench metadata only")
            current = frame["targets"]
            check(expected <= current.keys() <= baseline.keys(), "only the affected target may leave")
            for target, row in current.items():
                for field in ("epoch", "preferencesRevision"):
                    check(row[field] == baseline[target][field], ("unexpected publication", field))


def race(kind):
    async def run(root, binary, dist, port):
        async with pair(root, binary, dist, port) as (c, peer, left, right, central, state):
            views, body = await prepare(c, peer, left, right)
            success(await c.get("appearance"))  # Initialize the Python personal store before locking it.
            check(not rows(central), "fresh pair")
            # On an account mismatch Python retains the connection with a new
            # preference scope. Rust retires it. A revoked binding leaves both feeds.
            retained = kind == "account" and not binary
            visible = views if retained else views[:1]
            async with stream(peer, state) as ws:
                baseline = await first(ws)
                check(set(baseline) == {v["targetId"] for v in views}, "two live targets")
                for view in views:
                    row = baseline[view["targetId"]]
                    check(row["epoch"] == view["epoch"] and row["preferencesRevision"] == 0, "initial feed")
                await order_while_busy(c, (left, right), central, body, binary, kind)
                await check_notices(ws, baseline, visible)

            # Start a fresh feed to sample counters after the response, without
            # relying on the coalescing delay. Never count an absent target as 0.
            await count(peer, 0)
            counters = await revisions(peer, state, visible)
            check(counters == [0] * len(visible), "no preference notification")
            fresh = await read_views(peer, visible)
            check(fresh[0] == views[0], "first target unchanged")
            if retained:
                check(fresh[1] == views[1] | {"scope": fresh[1]["scope"]}, "no second target write")
                check(fresh[1]["scope"] and fresh[1]["scope"] != views[1]["scope"], "new Python scope")
            check(
                not any(h.calls("thread/resume") or h.calls("turn/start") for h in (left, right)), "no writes"
            )
            check(not rows(central), "no delayed write after unlocking")
            print("preferencesRevision", counters, "second target", "new scope" if retained else "absent")

    return run


if __name__ == "__main__":
    main(__doc__, {kind: race(kind) for kind in ("revoke", "account")})
