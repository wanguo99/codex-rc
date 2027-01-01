"""P2-08 F16. Observe protected display eviction through H108 and read-only approvals."""

import asyncio
import json

from rust_diff import check
from rust_fixture import ACTIVE, success
from test_rust_history_continuation import fetch
from test_rust_history_merge import LiveHistory, main
from test_rust_history_pages import ITEMS, item, page, turn


class Cache(LiveHistory):
    def __init__(self, root, mode):
        super().__init__(root, mode)
        self.lookup = ["answer"]

    def snapshot(self):
        return turn("current") | dict(
            itemsView="full", items=[item("answer", text="observed", completedAtMs=1000)]
        )

    async def rpc(self, ws, method, p):
        if method == ITEMS:
            check(ws in self.readers, "isolated reader")
            key = p["turnId"]
            if p.get("deferOutput"):
                return page(key, [item(name, text="disk") for name in self.lookup])
            return page(key, [item("file", "fileChange", changes=[dict(path="stub", diff="")])])
        return await super().rpc(ws, method, p)

    async def new_turn(self, key, count):
        await self.notify(
            "turn/completed",
            turn=turn(key)
            | dict(itemsView="full", items=[item(str(n), text="live-" + str(n)) for n in range(count)]),
        )

    async def request_approval(self, seq, entry):
        await self.notify("item/started", turnId="current", item=entry)
        params = dict(threadId=ACTIVE, turnId="current", itemId=entry["id"])
        if entry["type"] == "commandExecution":
            params["command"] = entry["command"]
        await self.primary.send(
            json.dumps(dict(id=seq, method="item/" + entry["type"] + "/requestApproval", params=params))
        )


async def overlay(w, key, *keys):
    w.host.latest = key
    w.host.lookup = list(keys)
    (row,) = (await fetch(w))["turns"]
    check(row["id"] == key, "wrong turn")
    return {x["id"]: x["text"] for x in row["items"]}


async def await_last(w, key, last):
    async with asyncio.timeout(8):
        while (await overlay(w, key, last))[last] != "live-" + last:
            await asyncio.sleep(0.05)


async def count(w):
    # One attached item plus 249 + 3*250. Replacing the same item at
    # exactly 1000 must not evict a turn. One additional item must.
    for key, size in [("first", 249), ("second", 250), ("third", 250), ("last", 250)]:
        await w.host.new_turn(key, size)
    await await_last(w, "last", "249")
    await w.host.notify("item/completed", turnId="last", item=item("249", text="updated"))
    async with asyncio.timeout(6):
        while (await overlay(w, "last", "249"))["249"] != "updated":
            await asyncio.sleep(0.05)
    check((await overlay(w, "current", "answer"))["answer"] == "observed", "premature eviction")
    await w.host.new_turn("extra", 1)
    await await_last(w, "extra", "0")
    check((await overlay(w, "current", "answer"))["answer"] == "disk", "oldest should be evicted")
    check((await overlay(w, "first", "0"))["0"] == "live-0", "second oldest should survive")


async def per_turn(w):
    await w.host.new_turn("long", 253)
    await await_last(w, "long", "252")
    check(
        await overlay(w, "long", "252", "3", "2", "0")
        == {"0": "disk", "2": "disk", "3": "live-3", "252": "live-252"},
        "250-item cut",
    )


async def pending_items(w, n):
    async with asyncio.timeout(8):
        while True:
            pending = success(await w.peer.get(w.thread() + "/interactions"))["pending"]
            if len(pending) == n:
                return pending
            await asyncio.sleep(0.05)


async def pressure(w):
    # Every protected item is below the 30,000-character preview cap. The
    # encoded control characters, not a single large message, exhaust 2 MiB.
    diff = "+fixture\n" * 900
    await w.host.request_approval(
        500, item("file", "fileChange", changes=[dict(path="fixture.txt", diff=diff, kind=dict(type="add"))])
    )
    (original,) = await pending_items(w, 1)
    check(original["diff"].endswith(diff) and "accept" in original["options"], "original file context")
    for n in range(12):
        await w.host.request_approval(
            501 + n,
            item(
                "command-" + str(n),
                "commandExecution",
                command="fixture " + str(n),
                cwd="/workspace",
                aggregatedOutput="\x01" * 30000,
            ),
        )
    pending = await pending_items(w, 13)
    (retained,) = [p for p in pending if p["method"] == "item/fileChange/requestApproval"]
    check(
        retained["diff"] == original["diff"] and retained["contextVersion"] == original["contextVersion"],
        "approval data must not shrink",
    )
    check(
        {(p["command"], p["cwd"]) for p in pending if p["method"] == "item/commandExecution/requestApproval"}
        == {("fixture " + str(n), "/workspace") for n in range(12)},
        "protected commands",
    )
    activity = success(await w.owner.get(w.thread() + "/turns/current/activity", params=dict(limit=1)))
    (preview,) = activity["items"]
    check(
        preview["id"] == "file" and preview["truncatedOutput"] and len(preview["output"]) < len(diff),
        "display-only truncation",
    )
    check(not w.host.responses, "no approval submitted")


if __name__ == "__main__":
    main(__doc__, Cache, count, per_turn, pressure)
