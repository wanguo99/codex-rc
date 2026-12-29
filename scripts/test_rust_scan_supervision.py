"""P2-04 native event barriers, shared scan lock, degradation and unindexed roots."""

import asyncio
import json
from time import monotonic
from uuid import UUID, uuid4

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, eventually, success
from test_rust_active_catalog import FIRST, Directory, main

DELAYS = (1, 2, 5, 10, 20)
# The final native row sorts before the first. Re-sorting the native list
# would let a late read overwrite the name notification for ACTIVE.
LAST = str(UUID(int=1))


class Supervisor(Directory):
    @staticmethod
    def kind(frame):
        if frame.get("method") == "thread/read" and frame["params"]["threadId"] == LAST:
            return "last"
        return Directory.kind(frame)

    def __init__(self, root):
        super().__init__(root)
        self.attempts = []

    async def rpc(self, ws, method, params):
        if method == "thread/loaded/list":
            self.attempts.append(monotonic())
            if self.view in ("events", "retire") and LAST in self.loaded:
                return {"data": [ACTIVE, LAST]}
        if method == "thread/start":
            # The native thread is loaded, but the index is still one turn behind.
            self.loaded.add(FIRST)
            return {"thread": self.meta(FIRST)}
        return await super().rpc(ws, method, params)

    async def inject(self, method, **params):
        # A withheld read and these events use the very same native socket.
        socket, _ = self.held[0]
        await socket.send(json.dumps({"method": method, "params": params}))


async def events(h):
    h.loaded.add(LAST)
    h.saved.add(LAST)
    async with h.hold("last", h.scan()) as task:
        check([v["threadId"] for v in h.calls("thread/read")[-2:]] == [ACTIVE, LAST], "native read order")
        h.loaded.remove(LAST)
        await h.inject("thread/closed", threadId=LAST)
        await h.inject("thread/name/updated", threadId=ACTIVE, threadName="After read")
        await h.release()
        result = await task
    check(h.attached() == [ACTIVE] and result["added"] == 0, "closed root revived by its late read")
    rows = await h.active({ACTIVE})
    check(rows[0]["title"] == "After read", "late snapshot overwrote newer name")
    h.loaded.add(LAST)
    result = await h.scan()
    check(
        result["added"] == 1 and h.attached() == sorted(h.loaded), "old removal blocked a new verified scan"
    )


async def retire(h):
    h.loaded.add(LAST)
    h.saved.add(LAST)
    async with h.hold("last", h.client.post(h.base + "/scan")) as task:
        h.account = "changed"
        await h.inject("account/updated")
        await h.release()
        response = await task
    check(response.status_code == 409, ("retired scan", response.status_code, response.json().get("code")))
    check(h.attached() == [ACTIVE], "stale scan dispatched on a retired account")
    response = await h.client.get(h.base + "/active-threads")
    check(response.status_code == 409, ("retired projection", response.status_code))


async def unsubscribe(h):
    h.loaded.add(LAST)
    h.saved.add(LAST)
    h.block = "last"
    async with h.watchers():

        async def reading():
            return h.held

        await eventually(reading, 7)
        check(len(h.held) == 1, "overlapping discovery")
    await asyncio.sleep(0.6)
    h.block = None
    await h.release()
    await asyncio.sleep(0.4)
    check(h.attached() == [ACTIVE], "subscription ended before the automatic resume")
    await h.health()
    await h.scan()
    await h.attached_once(LAST)


async def serialized(h):
    h.loaded.add(SAVED)
    before = len(h.attempts)
    async with h.hold("thread/loaded/list", h.scan()) as manual:
        async with h.watchers():
            queued = asyncio.create_task(h.scan())
            try:
                await asyncio.sleep(0.4)
                check(len(h.attempts) == before + 1 and not queued.done(), "simultaneous scans")
                h.block = None
                await h.release()
                first, second = await asyncio.gather(manual, queued)
                check(
                    first["added"] == 1 and second["added"] == second["removed"] == 0, "manual scan counters"
                )

                async def all_started():
                    return len(h.attempts) >= before + 3

                await eventually(all_started, 7)
                await h.active(h.loaded)
                check(h.attached() == sorted(h.loaded), "automatic and manual scans repeated resume")
            finally:
                queued.cancel()
                await asyncio.gather(queued, return_exceptions=True)


async def created(h):
    path = h.base + "/threads"
    body = {"operationId": str(uuid4()), "connectionEpoch": h.epoch, "cwd": h.cwd}
    async with h.hold("thread/loaded/list", h.scan()) as scan:
        creation = asyncio.create_task(h.client.post(path, json=body))
        try:
            await asyncio.sleep(0.3)
            check(not h.calls("thread/start") and not creation.done(), "create skipped pending scan")
            h.block = None
            await h.release()
            await scan
            result = success(await creation)
        finally:
            creation.cancel()
            await asyncio.gather(creation, return_exceptions=True)
    check(result["state"] == "confirmed" and result["threadId"] == FIRST, "new root")
    await h.active({ACTIVE, FIRST})
    for indexed in (False, True):
        if indexed:
            h.saved.add(FIRST)
        result = await h.scan()
        check(result["total"] == 2 and result["removed"] == result["added"] == 0, "blank root lost")
        page = success(await h.client.get(path))
        ids = [row["id"] for row in page["threads"]]
        check(ids.count(FIRST) == 1 and FIRST in page["loadedIds"], ("history visibility", indexed))
        check(indexed or ids[0] == FIRST, "unindexed root not on top")
        await h.active({ACTIVE, FIRST})
    # The root stays loaded. Its saved record now belongs outside this account.
    h.saved.remove(FIRST)
    result = await h.scan()
    check(result["removed"] == 1 and result["total"] == 1, "created exception survived materialization")
    await h.active({ACTIVE})
    check(
        h.attached() == [ACTIVE] and h.calls("thread/start") == [{"cwd": h.cwd}],
        "duplicate attachment or creation",
    )


async def backoff(h):
    h.attempts.clear()
    h.bad = True
    async with h.watchers():
        for index, delay in enumerate((0, *DELAYS)):

            async def started():
                return len(h.attempts) > index

            await eventually(started, delay + 6)
            if index:
                elapsed = h.attempts[index] - h.attempts[index - 1]
                check(delay - 0.1 <= elapsed <= delay + 3, ("retry interval", index, round(elapsed, 2)))
            await asyncio.sleep(0.35)
            await h.health("invalid_response", index + 1, degraded=index == len(DELAYS))
            if h.diagnostics:
                # The third interval equals both Uvicorn's and HTTPX's
                # five-second idle boundary. Finish each pair of reads on
                # the wire before waiting. Keep the workbench WSS connected.
                response = await h.client.get("diagnostics", headers={"Connection": "close"})
                report = success(response)
                scan = next(t for t in report["targets"] if h.base == "targets/" + t["targetId"])["scan"]
                check(bool(scan["nextRetryAt"]) == (index < len(DELAYS)), "pending retry visibility")
            await h.notification(FIRST)
        # Even fresh native events cannot reset a degraded scan's budget.
        await asyncio.sleep(6)
        check(len(h.attempts) == 6, "automatic scan after retry budget")
        await h.active(set(), False)
        h.bad = False
        await h.scan()
        await h.active({ACTIVE})
        await h.health()
        h.saved.add(FIRST)
        h.loaded.add(FIRST)
        await h.notification(FIRST)
        await h.attached_once(FIRST)
    check(
        h.attached() == sorted([ACTIVE, ACTIVE, FIRST]), "manual recovery invalidated subscription continuity"
    )


if __name__ == "__main__":
    main({fn.__name__: fn for fn in (events, retire, unsubscribe, serialized, created, backoff)}, Supervisor)
