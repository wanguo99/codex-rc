"""P2-05 F16-007/008/009. Isolated resume snapshots and interruption boundaries."""

import asyncio
import json
from time import monotonic

from rust_diff import check
from rust_fixture import ACTIVE, approval, success
from test_rust_history_continuation import Continuation, main, reply
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_reading_position import refused

HEAD = "synthetic-turn"


class Warm(Continuation):
    def __init__(self, root, mode):
        super().__init__(root, mode)
        self.blocked_at = 0

    async def rpc(self, ws, method, p):
        if method == "thread/resume" and self.mode == "late":
            result = await super().rpc(ws, method, p)
            result["initialTurnsPage"]["data"][0]["status"] = "inProgress"
            result["thread"]["status"] = dict(type="active", activeFlags=[])
            return result
        if method == "thread/resume" and self.mode == "timeout":
            await ws.send(json.dumps(approval()))
        if method == TURNS and p.get("cursor") == "prior" and self.mode in ("older", "late", "duplicate"):
            check(p["limit"] == 2 and p["itemsView"] == "notLoaded", "compact predecessor request")
            if self.mode == "late":
                params = dict(threadId=ACTIVE, turnId=HEAD, itemId="newest", delta=" suffix")
                await ws.send(json.dumps(dict(method="item/agentMessage/delta", params=params)))
            tail = HEAD if self.mode == "duplicate" else "earliest"
            return {"data": [turn("prior"), turn(tail)], "nextCursor": "manual"}
        if method != ITEMS:
            return await super().rpc(ws, method, p)
        check(ws in self.readers, "items require a separate read-only channel")
        self.attempts.append((ws, p))
        key = p["turnId"]
        n = len(self.attempts)
        if self.mode == "single":
            await ws.close(code=1009)
            return {}
        check(p["deferImages"] and p["deferOutput"] == dict(commandExecution=True, mcpToolCall=True), "defer")
        if self.mode in ("older", "late", "duplicate"):
            return page(key, [reply("newest" if key == HEAD else key)])
        if self.mode == "count":
            return page(key, [reply(str(n))], str(n))
        if self.mode == "bytes":
            # Cross the UTF-8 byte budget on one indivisible page.
            return page(key, [item("large", text="汉🙂" * 310000)], "large-more")
        if self.mode == "revoke":
            self.saved.discard(ACTIVE)
            self.loaded.discard(ACTIVE)
            await self.primary.send(json.dumps(dict(method="thread/closed", params=dict(threadId=ACTIVE))))
            self.pause.set()
            await self.gate.wait()
            return page(key, [reply("stale")], "revoked")
        if n == 1:
            return page(key, [reply("newest")], "pending")
        if self.mode == "timeout":
            self.blocked_at = monotonic()
            self.pause.set()
            await self.gate.wait()
            return page(key, [reply("delayed")])
        if self.mode == "stalled":
            return page(key, [reply("stale")], "pending")
        return page("foreign", [reply("foreign")])


async def snapshot(w):
    async with asyncio.timeout(10):
        while (
            not w.host.calls("thread/resume")
            or not success(await w.peer.get(w.thread() + "/control"))["thread"]["attached"]
        ):
            await asyncio.sleep(0.04)
        scope = dict(target=w.base.split("/")[-1], threadId=ACTIVE, epoch=w.query["epoch"])
        await w.socket.send(json.dumps(dict(type="transcript.subscribe", scope=scope, subscription=1)))
        while True:
            frame = json.loads(await w.socket.recv())
            if frame["type"] == "transcript.live":
                return frame["turns"]


async def verify(w):
    h = w.host
    mode = h.mode
    try:
        if mode == "revoke":
            async with asyncio.timeout(6):
                await h.pause.wait()
                while True:
                    response = await w.peer.get(w.thread() + "/control")
                    if response.status_code in (404, 409):
                        break
                    await asyncio.sleep(0.04)
            h.gate.set()
            refused(await w.peer.get(w.thread() + "/transcript"), 404)
            check(len(h.attempts) == 1, "removed attachment must never advance")
            return
        turns = await snapshot(w)
        check(len(h.calls("thread/resume")) == 1, "one attachment only")
        check(turns[-1]["id"] == HEAD, "newest turn remains authoritative")
        ids = [row["id"] for row in turns[-1]["items"]]
        if mode in ("older", "late"):
            check(
                [p["turnId"] for ws, p in h.attempts] == [HEAD, "prior", "earliest"],
                "at most two prior turns",
            )
            check([t["id"] for t in turns] == ["prior", HEAD], "chronological live window")
            if mode == "late":
                check(turns[-1]["items"][0]["text"] == "newest suffix", "delta survived previous turn fetch")
        elif mode == "duplicate":
            check(len(h.attempts) == 1 and ids == ["newest"], "reject the duplicate metadata batch")
        elif mode == "count":
            check(
                len(h.attempts) == 12 and ids == list(map(str, range(12, 0, -1))),
                "twelve indivisible reads retain chronological order",
            )
        elif mode == "bytes":
            check(len(h.attempts) == 1 and ids == ["large"], "large first batch consumes the budget")
            check(turns[-1]["items"][0]["truncatedText"], "bounded frame preview")
        else:
            check(len(h.attempts) == 2 and ids == ["newest"], "verified suffix only")
            if mode == "timeout":
                check(h.pause.is_set() and monotonic() - h.blocked_at < 4, "independent history timeout")
                pending = success(await w.peer.get(w.thread() + "/interactions"))["pending"]
                check(len(pending) == 1, "approval survives delayed history")
        if mode not in ("older", "late", "duplicate"):
            check(not any(c.get("cursor") for c in h.calls(TURNS)), "no older metadata past a gap")
    finally:
        h.gate.set()


async def single(w):
    refused(await w.owner.get(w.thread() + "/transcript"), 409)
    check([args["limit"] for _, args in w.host.attempts] == [4, 2, 1], "do not retry oversized singleton")
    check(len({ws for ws, _ in w.host.attempts}) == 3, "retired failed channels")
    check(success(await w.peer.get(w.base + "/preferences"))["epoch"] == w.query["epoch"], "primary intact")


if __name__ == "__main__":
    cases = dict.fromkeys(
        ("older", "late", "duplicate", "count", "bytes", "timeout", "stalled", "foreign", "revoke"), verify
    )
    cases["single"] = single
    main(__doc__, Warm, cases, live_scenario=verify)
