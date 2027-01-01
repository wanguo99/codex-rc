"""P2-10 F16-069. Inspect H108, activity and version after late or omitted data."""

import asyncio
import json
from types import SimpleNamespace

from rust_diff import check
from rust_fixture import SAVED, success
from test_rust_history_continuation import fetch
from test_rust_history_merge import LiveHistory, main
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_live_negotiation import initial
from test_rust_live_scope import Stream

FIELDS = {"answer": "agentMessage/delta", "proposal": "plan/delta", "run": "commandExecution/outputDelta"}
PREFIX = "prefix-"


class Deltas(LiveHistory):
    def __init__(self, root, mode):
        super().__init__(root, mode)
        self.running = mode != "terminal"

    def snapshot(self):
        state = "inProgress" if self.running else "completed"
        return dict(
            id="current",
            status=state,
            itemsView="full",
            items=[
                item("answer", text=PREFIX, startedAtMs=1000),
                item("proposal", "plan", text=PREFIX),
                item("run", "commandExecution", command="fixture", aggregatedOutput=PREFIX),
            ],
        )

    async def rpc(self, ws, method, p):
        if method == TURNS:
            return {"data": [turn("current")]}
        if method == ITEMS:
            check(ws in self.readers and p["turnId"] == "current", "scoped item read")
            if p.get("deferOutput"):
                return page(
                    "current",
                    [item("proposal", "plan", text="older plan"), item("answer", text="older agent")],
                )
            return page(
                "current", [item("run", "commandExecution", command="fixture", aggregatedOutput="older")]
            )
        return await super().rpc(ws, method, p)

    async def delta(self, extra, keys=FIELDS):
        for key in keys:
            await self.notify("item/" + FIELDS[key], turnId="current", itemId=key, delta=extra)


async def projected(w, marker):
    # Use the ordered model notification as a barrier on the primary native
    # socket so an unchanged prefix cannot pass before the delta was consumed.
    await w.host.notify("model/rerouted", turnId="current", toModel=marker)
    async with asyncio.timeout(6):
        while True:
            (row,) = (await fetch(w))["turns"]
            if row.get("actualModel") == marker:
                break
            await asyncio.sleep(0.04)
    (command,) = success(await w.peer.get(w.thread() + "/turns/current/activity", params=dict(limit=1)))[
        "items"
    ]
    items = {it["id"]: it for it in row["items"]}
    check(set(items) == {"answer", "proposal"} and command["id"] == "run", "three projections")
    check(items["proposal"]["type"] == "agentMessage", "plan shown as reply")
    version = success(await w.peer.get(w.thread() + "/control"))["thread"]["lastAgentVersion"]
    check(bool(version) and version == items["answer"].get("contentVersion"), "native message version")
    return items["answer"], items["proposal"], command, version


async def omitted(w):
    await w.host.delta("x" * 30000)
    answer, plan, command, version = await projected(w, "before")
    check(answer.get("status") == plan.get("status") == "inProgress", "active delta status")
    for row, field, flag in [
        (answer, "text", "truncatedText"),
        (plan, "text", "truncatedText"),
        (command, "output", "truncatedOutput"),
    ]:
        # H108 always budgets 30 items, even in a page with only two.
        # Explicit activity, unlike H108, supports a one-item page.
        prefix = row[field]
        check(
            row.get(flag)
            and prefix.startswith(PREFIX)
            and prefix == PREFIX + "x" * (len(prefix) - len(PREFIX)),
            "contiguous prefix",
        )
        check(
            len(prefix) == 30000 if field == "output" else len(prefix) < 30000, "separate HTTP and cache caps"
        )
    reader = Stream(w.socket, SimpleNamespace(base=w.base, epoch=w.query["epoch"]))
    hello = await reader.read()
    check(hello["type"] == "targets.changed", "authenticated reader")
    reader.recovery = hello.get("transcriptRecoveryV1") is True
    first = await initial(reader, activity=True)
    texts = first["turns"][-1]["items"]
    check(
        {r["id"] for r in texts} == {"answer", "proposal"}
        and all(
            r["status"] == "inProgress" and r["truncatedText"] and len(r["text"]) == 30000 for r in texts
        ),
        "omitted live prefixes",
    )
    await w.host.delta("-later")
    a, b, c, updated = await projected(w, "after")
    check(
        (a["text"], b["text"], c["output"]) == (answer["text"], plan["text"], command["output"]),
        "no suffix after omission",
    )
    check(updated != version, "new data changes version despite identical display")
    # Only the model barrier changes the projected turn. The assistant's
    # version is private to H108 and control, not a synthetic text patch.
    update = await reader.live()
    check(
        update["streamId"] == first["streamId"]
        and update["baseSeq"] == 1
        and update["seq"] == 2
        and update["turns"][-1].get("actualModel") == "after"
        and not update["turns"][-1]["items"]
        and "activity" not in update,
        "an omitted suffix escaped on the live feed",
    )
    again = await initial(reader, activity=True)
    check(
        again["turns"][-1]["items"] == texts and again["activity"] == first["activity"],
        "omitted suffix in renewed snapshot",
    )


async def completed(w):
    for raw in [
        item("answer", text="final answer"),
        item("proposal", "plan", text="final plan"),
        item("run", "commandExecution", command="fixture", aggregatedOutput="final output"),
    ]:
        await w.host.notify("item/completed", turnId="current", item=raw, completedAtMs=3400)
    before = await projected(w, "first")
    await w.host.delta("-later")
    after = await projected(w, "second")
    check(before == after, "late output changed final content, metadata or version")
    a, b, c, _ = after
    check(
        (a["text"], b["text"], c["output"]) == ("final answer", "final plan", "final output"),
        "completed values",
    )
    check(b["status"] == "completed" and c["completedAtMs"] == 3400, "late plan must not reopen")


async def scoped(w):
    # Matching turn and item IDs on a different, dormant thread cannot
    # contribute to this thread or cause that other thread to be attached.
    await w.host.primary.send(
        json.dumps(
            dict(
                method="item/plan/delta",
                params=dict(threadId=SAVED, turnId="current", itemId="proposal", delta="foreign"),
            )
        )
    )
    await w.host.delta("owned", ("proposal",))
    _, plan, _, _ = await projected(w, "scoped")
    check(plan["text"] == PREFIX + "owned", "plan scoped to original thread")
    check(plan.get("status") == "inProgress", "plan is still streaming")


async def terminal(w):
    before = await projected(w, "old")
    await w.host.delta("-late", ("answer", "proposal"))
    after = await projected(w, "new")
    check(before == after and after[0]["text"] == after[1]["text"] == PREFIX, "completed turn closed to text")
    # A command whose last output is still in flight is independent of
    # the chat turn's terminal state.
    await w.host.delta("-drained", ("run",))
    a, b, command, version = await projected(w, "drained")
    check(
        command["output"] == PREFIX + "-drained" and (a, b, version) == (before[0], before[1], before[3]),
        "lost trailing command output",
    )


if __name__ == "__main__":
    main(__doc__, Deltas, omitted, completed, terminal, scoped)
