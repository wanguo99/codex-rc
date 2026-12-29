"""P6-01. Owner diagnostics and real workbench delivery over disposable SSH and TLS."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager, closing
from functools import partial
import sqlite3

from rust_diff import check
from rust_fixture import ENROLL, eventually, login, success
from test_rust_admission import Target
from test_rust_device_switch import expire
from test_rust_diagnostics import HIDDEN, DiagnosticHost, counts, seed, snapshot, stalled
from test_rust_roles import create
from test_rust_shared_reads import blocked
from test_rust_start_claim import pins
from test_rust_update_access import public
from test_rust_workspace_frames import count, first, main, ping, pong, profile, stream


class Host(DiagnosticHost):
    broken_scan = False
    unknown = False

    async def rpc(self, ws, method, params):
        if method == "thread/loaded/list" and self.broken_scan:
            return {"data": [None]}
        if self.unknown:
            if method == "account/read":
                check(params == {"refreshToken": False}, "unexpected refresh")
                return {"account": {"type": "chatgpt"}}
            if method == "accountSession/list":
                check(params == {"refreshWorkspaceMetadata": False}, "unexpected refresh")
                return {"sessions": []}
        if method == "account/read" and self.account in (None, "apiKey"):
            return {
                "account": None if self.account is None else {"type": "apiKey"},
                "requiresOpenaiAuth": False,
            }
        return await super().rpc(ws, method, params)


@asynccontextmanager
async def fleet(root, binary, dist, port, size=2, *, broken=False, accountless=False):
    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(Host(root / str(i)).listen()) for i in range(size)]
        hosts[-1].broken_scan = broken
        if accountless:
            hosts[0].account, hosts[1].account = None, "apiKey"
        pins(root, hosts)
        admin, _, url, state, database = await stack.enter_async_context(profile(root, binary, dist, port))
        _, password = await create(admin, url, state, "worker")
        owner = await stack.enter_async_context(login(url, state, password, "worker"))
        db = stack.enter_context(closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)))
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        targets = []
        for host in hosts:
            link = success(await owner.post(ENROLL, json=host.enrollment(False)))
            check(link["state"] == "online" and link["connectionEpoch"], "online fixture")
            targets.append(Target(owner, host, db, link))
        epochs = [t.epoch for t in targets]
        yield owner, admin, targets, state, password
        for target, initial in zip(targets, epochs, strict=True):
            host = target.host
            check(len(host.auth) == (1 if target.epoch == initial else 2), "unexpected SSH recovery")
            check(not host.unexpected and not host.responses, "no native write or reply")
            for method in ("thread/start", "thread/resume", "turn/start", "turn/steer", "turn/interrupt"):
                check(not host.calls(method), f"unexpected {method}")


async def scans(root, binary, dist, port):
    async with fleet(root, binary, dist, port, broken=True) as (owner, admin, targets, state, _):
        healthy, broken = targets

        async def observed():
            view = await snapshot(owner, streams=1)
            check(set(view) == {healthy.id, broken.id}, "only owned targets")
            good, bad = (view[t.id]["scan"] for t in targets)
            return good["lastSuccessAt"] and bad["consecutiveFailures"]

        # Python starts discovery with its first workbench. The Rust
        # connection has an initial scan even before that subscription.
        async with stream(owner, state) as ws:
            await versions(ws, *targets)
            await eventually(observed)
        await count(owner, 0)
        view = await snapshot(owner)
        for target in targets:
            check(view[target.id]["scan"]["epoch"] == target.epoch, "current scan generation")
            counts(view, target, (0, 0, 0))
        scan = view[broken.id]["scan"]
        check(
            scan["lastSuccessAt"] is None
            and scan["stale"]
            and scan["staleSince"]
            and scan["consecutiveFailures"] == len(broken.host.calls("thread/loaded/list")) >= 1
            and scan["errorCode"] == "invalid_response"
            and scan["nextRetryAt"] is None
            and not scan["degraded"],
            "failed first scan must not invent a success",
        )
        check(not view[healthy.id]["scan"]["stale"], "independent healthy scan")
        check(not await snapshot(admin), "no administrator override")
        before = [len(t.host.frames) for t in targets]
        check(await snapshot(owner) == view, "stable idle diagnostics")
        check(before == [len(t.host.frames) for t in targets], "GET triggered a native read")
        broken.host.broken_scan = False
        success(await owner.post(broken.base + "/scan"))
        after = await snapshot(owner)
        fixed = after[broken.id]["scan"]
        check(
            fixed["epoch"] == broken.epoch
            and fixed["lastSuccessAt"]
            and not fixed["stale"]
            and fixed["staleSince"] is None
            and fixed["errorCode"] is None
            and fixed["consecutiveFailures"] == 0,
            "first successful scan",
        )
        check(after[healthy.id] == view[healthy.id], "unrelated target changed")


def ledger(db):
    return (
        db.execute("SELECT * FROM central_operations ORDER BY target_id, operation_id").fetchall(),
        db.execute("SELECT * FROM central_batches ORDER BY target_id, batch_id").fetchall(),
        db.execute("SELECT * FROM central_batch_members ORDER BY target_id, batch_id, position").fetchall(),
    )


async def budget(root, binary, dist, port):
    async with fleet(root, binary, dist, port, 4) as (owner, admin, targets, _, _):
        # Saturate three separate target budgets. The fourth target has
        # unresolved records and free local slots, but no free owner slot.
        busy, idle = targets[:3], targets[3]
        await seed(idle)
        original = ledger(idle.db)
        counts(await snapshot(owner), idle)
        async with AsyncExitStack() as stack:
            pages = []
            for target in busy:
                read = await stack.enter_async_context(blocked(target.host, "catalog", 4))
                for index in range(4):
                    pages.append(read(owner, target.base + "/threads", {"search": f"query-{index}"}))
            await asyncio.gather(*(t.host.wait(4) for t in busy))
            before = [len(t.host.frames) for t in targets]
            view = await asyncio.wait_for(snapshot(owner, reads=12), 1)
            check([view[t.id]["inFlightReads"] for t in targets] == [4, 4, 4, 0], "owner read budget")
            counts(view, idle, HIDDEN)
            check(not await snapshot(admin), "foreign load leaked")
            check(before == [len(t.host.frames) for t in targets], "busy diagnostics dispatched")
            for target in busy:
                for _ in range(4):
                    await target.host.release()
            for page in await asyncio.gather(*pages):
                success(page)
        counts(await snapshot(owner), idle)
        check(ledger(idle.db) == original, "journal changed while busy")


async def identities(root, binary, dist, port):
    async with (
        fleet(root, binary, dist, port) as (owner, admin, targets, state, password),
        login(owner.headers["Origin"], state, password, "worker") as peer,
    ):
        a, b = targets
        for t in targets:
            await seed(t)
        original = ledger(a.db)
        start = [len(t.host.frames) for t in targets]
        # Both native replies must be withheld concurrently. The shared
        # fixture checks the half-second deadline and releases late replies.
        await stalled(a, b)
        a.host.unknown = True
        view = await snapshot(owner)
        counts(view, a, HIDDEN)
        counts(view, b)
        check(len(a.host.calls("accountSession/list")) == 1, "missing native identity")
        a.host.unknown = False
        view = await snapshot(peer)
        for t in targets:
            counts(view, t)
            check(view[t.id]["scan"]["epoch"] == t.epoch, "late probe retired live target")

        # Revoke the initiating device after both probes are on the wire.
        # The owner's other device must retain the original connections.
        async with blocked(a.host, "account/read", 1) as read, blocked(b.host, "account/read", 1):
            job = read(peer, "diagnostics")
            await asyncio.gather(a.host.wait(1), b.host.wait(1))
            expire(a.db, peer)
            await asyncio.gather(a.host.release(), b.host.release())
            response = await job
            check(response.status_code == 403, "retired device received diagnostics")
            check(all(t.id not in response.text for t in targets), "private targets after expiry")
        check((await peer.get("diagnostics")).status_code == 401, "expired device reused")
        check(not await snapshot(admin), "administrator acquired worker diagnostics")

        # Lose just one grant while the other target is still being verified.
        async with blocked(b.host, "account/read", 1) as read:
            job = read(owner, "diagnostics")
            await b.host.wait(1)
            with a.db:
                changed = a.db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (a.id,))
                check(changed.rowcount == 1, "fixture grant")
            await b.host.release()
            response = await job
            view = {t["targetId"]: t for t in success(response)["targets"]}
            check(a.id not in response.text and set(view) == {b.id}, "lost target grant")
            counts(view, b)
        before = len(a.host.frames)
        view = await snapshot(owner)
        check(set(view) == {b.id} and len(a.host.frames) == before, "read-only grant probed")
        counts(view, b)
        check(ledger(a.db) == original, "diagnostics reconciled an operation or batch")
        for t, index in zip(targets, start, strict=True):
            methods = {f.get("method") for f in t.host.frames[index:]}
            check(methods <= {"account/read", "accountSession/list"}, "diagnostics dispatched native work")


async def epochs(root, binary, dist, port):
    # Explicit logout and API-key identities both have connection-scoped
    # receipts. A fresh connection of the same kind cannot inherit them.
    async with fleet(root, binary, dist, port, accountless=True) as (owner, _, targets, _, _):
        for target in targets:
            await seed(target)
        original = ledger(targets[0].db)
        current = await snapshot(owner)
        for target in targets:
            counts(current, target)
            target.host.unknown = True
        unknown = await snapshot(owner)
        for target in targets:
            counts(unknown, target, HIDDEN)
            target.host.unknown = False
            await target.switch(target.host.account)
        changed = await snapshot(owner)
        for target in targets:
            counts(changed, target, (0, 0, 0))
            check(changed[target.id]["scan"]["epoch"] == target.epoch, "new scan generation")
        check(ledger(targets[0].db) == original, "new connection replayed a receipt")


async def overlap(root, binary, dist, port, *, mode="account"):
    async with (
        fleet(root, binary, dist, port, accountless=mode != "account") as (
            owner,
            _,
            targets,
            state,
            password,
        ),
        login(owner.headers["Origin"], state, password, "worker") as peer,
    ):
        a, b = reversed(targets) if mode == "api_key" else targets
        for target in targets:
            await seed(target)
        original = ledger(a.db)
        async with blocked(a.host, "account/read", 2) as read, blocked(b.host, "account/read", 2):
            slow = read(owner, "diagnostics")
            await asyncio.gather(a.host.wait(1), b.host.wait(1))
            # Let a second snapshot run on both connections while only
            # the first snapshot's B reply is still withheld.
            a.host.block = b.host.block = None
            await a.host.release()
            a.host.unknown = True
            recent = await snapshot(peer, reads=1)
            check(recent[b.id]["inFlightReads"] == 1 and not slow.done(), "overlapping snapshots")
            counts(recent, a, HIDDEN)
            counts(recent, b)
            await b.host.release()
            result = success(await slow)
            check(result["inFlightReads"] == 0, "leaked identity slot")
            view = {row["targetId"]: row for row in result["targets"]}
            counts(view, b)
            if binary:
                counts(view, a, HIDDEN)
            else:
                # Preserve the observed Python divergence. It publishes A's
                # older proof even after the newer check returned unknown.
                counts(view, a)
                print("Python reference difference: older snapshot still exposes pending counts", flush=True)
        a.host.unknown = False
        fresh = await snapshot(owner)
        for target in targets:
            counts(fresh, target)
        check(ledger(a.db) == original, "overlapping reads changed the journal")


async def versions(ws, *targets):
    rows = await first(ws)
    check(set(rows) == {t.id for t in targets}, "authorized online versions only")
    for target in targets:
        row = rows[target.id]
        check(set(row) == {"epoch", "revision", "catalogRevision", "preferencesRevision"}, "metadata only")
        check(row["epoch"] == target.epoch, "wrong connection epoch")
        check(all(type(n) is int and n >= 0 for k, n in row.items() if k != "epoch"), "invalid versions")
    return rows


async def notify(target):
    await target.host.broadcast({"method": "account/rateLimits/updated", "params": {}})


async def baseline(ws, targets):
    # Drain the workbench's initial per-target scan publications before
    # attributing a revision to the injected native notification.
    async with asyncio.timeout(8):
        rows = await versions(ws, *targets)
        while True:
            try:
                rows = await asyncio.wait_for(versions(ws, *targets), 0.5)
            except TimeoutError:
                return rows


async def delivery(root, binary, dist, port):
    async with (
        fleet(root, binary, dist, port) as (owner, admin, targets, state, _),
        public(owner.headers["Origin"], state) as guest,
    ):
        survivor, lost = targets

        async def ready():
            check(success(await guest.get("health/ready")) == {"status": "ready"}, "public readiness")

        await ready()
        check((await guest.get("diagnostics")).status_code == 401, "private fleet")
        await count(owner, 0)
        async with stream(admin, state) as outside:
            check(await first(outside) == {}, "administrator saw another owner's targets")
            async with stream(owner, state) as ws:
                initial = await baseline(ws, targets)
                await count(owner, 1)
                check(not await snapshot(admin, streams=1), "foreign diagnostics")
                # Stop just one real TLS reader. A second client confirms the
                # event was published while the first misses its deadline.
                async with stream(owner, state) as paused:
                    check(await versions(paused, *targets) == initial, "same owner baseline")
                    await count(owner, 2)
                    paused.transport.pause_reading()
                    try:
                        await notify(survivor)
                        changed = await versions(ws, *targets)
                        check(changed[lost.id] == initial[lost.id], "unrelated version changed")
                        check(changed[survivor.id]["revision"] > initial[survivor.id]["revision"], "delivery")
                        try:
                            await asyncio.wait_for(paused.recv(), 0.5)
                        except TimeoutError:
                            await ready()
                        else:
                            raise AssertionError("paused listener unexpectedly received a frame")
                    finally:
                        paused.transport.resume_reading()
                    check(await versions(paused, *targets) == changed, "paused reader caught up")
                await count(owner, 1)

                # Lose one actual SSH transport, without a manual disconnect
                # or saved credentials. Keep the same WSS for the next change.
                check(lost.host.channels, "live SSH transport")
                for channel in list(lost.host.channels):
                    channel.abort()
                remaining = await versions(ws, survivor)

                async def failed():
                    view = await snapshot(owner, streams=1)
                    return view if view[lost.id]["state"] == "failed" else None

                view = await eventually(failed)
                check(view[lost.id]["scan"] is None, "retired scan")
                check(view[survivor.id]["state"] == "online", "healthy neighbor")
                check(view[survivor.id]["scan"]["epoch"] == survivor.epoch, "surviving epoch")
                await ready()
                await notify(survivor)
                after = await versions(ws, survivor)
                check(after[survivor.id]["revision"] > remaining[survivor.id]["revision"], "post-loss event")
                check(not await snapshot(admin, streams=1), "administrator learned failure")
                await outside.send(ping(1))
                await pong(outside, 1)
            await count(owner, 0)
            await count(admin, 1)
        await count(admin, 0)
        await ready()


if __name__ == "__main__":
    main(
        __doc__,
        dict(
            scans=scans,
            budget=budget,
            identities=identities,
            epochs=epochs,
            delivery=delivery,
            overlap=overlap,
            overlap_anonymous=partial(overlap, mode="anonymous"),
            overlap_api_key=partial(overlap, mode="api_key"),
        ),
    )
