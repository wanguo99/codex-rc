"""P4-03. A valid history cursor may still skip a newer proposal."""

from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import main
from test_rust_plan_history import Fixture, digest
from test_rust_history_pages import TURNS, ITEMS, turn, item, page
from test_rust_intent import hidden


class Chain(Fixture):
    enabled = True

    async def rpc(self, ws, method, p):
        if self.enabled and method == TURNS:
            k = p.get("cursor") or "h"
            return dict(data=[turn(k)], nextCursor=dict(h="r", r="m", m="o").get(k))
        if self.enabled and method == ITEMS:
            k = p["turnId"]
            return page(k, [item("id" + k, "plan" if k in ("r", "o") else "agentMessage", text=k)])
        return await super().rpc(ws, method, p)


async def exercise(t, peer, outsider):
    h, c = t.host, t.client
    path = t.thread(0) + "/transcript"

    async def read(pos=None):
        return success(await c.get(path, params={"cursor": pos} if pos else {}))["nextCursor"]

    async def plan():
        return success(await peer.get(t.thread(0) + "/details?section=plan"))["proposal"]

    hidden(await outsider.get(path))
    old = await read(await read())
    check(old and not h.calls("thread/resume"), "saved")
    h.enabled = False
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "attach")
    h.enabled = True
    first = await read()
    check(first and not await plan(), "warm")
    await read(old)
    check(not await plan(), "skip")
    await read(first)
    v = await plan()
    check(v and v["text"] == "r" and v["revision"] == digest(h.threads[0], "r"), "recent")
    await read(old)
    check(await plan() == v, "older page replaced proposal")


if __name__ == "__main__":
    main(Chain, exercise)
