"""P2-08. Observe cache pressure and pending revisions without responding to a request."""

import asyncio
import json

from rust_diff import check
from rust_fixture import ACTIVE
from test_rust_history_cache import Cache, overlay, pending_items
from test_rust_history_merge import main
from test_rust_history_pages import item, turn


class Pressure(Cache):
    async def rpc(self, ws, method, p):
        if method == "thread/items/read":
            check(p == dict(threadId=ACTIVE, turnId="current", itemIds=["file"]), "unrelated context lookup")
            # The Python backend may separately query one missing request.
            # No old patch may be reconstructed from the display cache.
            return {"data": []}
        return await super().rpc(ws, method, p)


def patch(text):
    return dict(path="fixture.txt", diff=text, kind=dict(type="update"))


async def wait_text(w, key, ident, expected):
    async with asyncio.timeout(10):
        while (await overlay(w, key, ident))[ident] != expected:
            await asyncio.sleep(0.05)


async def tiers(w):
    # At first, eviction of one unprotected turn suffices. More pressure
    # must retain the active, newest and pending turns plus their anchors.
    await w.host.request_approval(301, item("file", "fileChange", changes=[patch("evidence")]))
    (original,) = await pending_items(w, 1)
    for name in ("old", "tail"):
        await w.host.notify("item/completed", turnId="current", item=item(name, text=name))
    await w.host.notify(
        "turn/completed",
        turn=turn("unprotected")
        | dict(items=[item("marker", text="remove"), item("excess", text="x" * 30000)]),
    )
    await wait_text(w, "unprotected", "marker", "remove")
    await w.host.notify(
        "turn/started",
        turn=turn("running")
        | dict(
            status="inProgress",
            items=[item("big" + str(i), text="\x01" * 30000) for i in range(11)]
            + [item("anchor", text="active")],
        ),
    )
    await wait_text(w, "running", "anchor", "active")
    # Native active turn is part of Python's public context version. Compare
    # the version only across pressure with an unchanged active turn.
    (before_pressure,) = await pending_items(w, 1)
    check(
        before_pressure["contextVersion"] != original["contextVersion"], "new turn retained obsolete version"
    )
    check((await overlay(w, "unprotected", "marker"))["marker"] == "remove", "early eviction")
    await w.host.notify(
        "turn/completed",
        turn=turn("latest") | dict(items=[item("more", text="\x01" * 16500), item("anchor", text="new")]),
    )
    await wait_text(w, "latest", "anchor", "new")
    check((await overlay(w, "unprotected", "marker"))["marker"] == "disk", "old turn survived overflow")
    check((await overlay(w, "current", "old"))["old"] == "old", "pending turn shrank first")
    await w.host.notify("item/completed", turnId="latest", item=item("more", text="\x01" * 30000))
    await wait_text(w, "current", "old", "disk")
    check((await overlay(w, "current", "tail"))["tail"] == "tail", "lost pending tail")
    check((await overlay(w, "running", "anchor"))["anchor"] == "active", "lost active turn")
    check((await overlay(w, "latest", "anchor"))["anchor"] == "new", "lost latest turn")
    (retained,) = await pending_items(w, 1)
    check(
        retained["contextVersion"] == before_pressure["contextVersion"]
        and retained["diff"] == original["diff"],
        "cache eviction changed a pending decision",
    )


async def wait_patch(w, condition):
    async with asyncio.timeout(8):
        while True:
            (request,) = await pending_items(w, 1)
            if condition(request):
                return request
            await asyncio.sleep(0.05)


async def revisions(w):
    host = w.host
    await host.request_approval(401, item("file", "fileChange", changes=[patch("initial")]))
    (original,) = await pending_items(w, 1)
    check(original["diff"] == "修改 fixture.txt\ninitial", "first revision")
    address = dict(turnId="current", itemId="file")
    await host.notify("item/fileChange/patchUpdated", **address, changes=[patch("updated")])
    newer = await wait_patch(w, lambda p: p.get("diff", "").endswith("updated"))
    check(
        newer["key"] == original["key"] and newer["contextVersion"] != original["contextVersion"],
        "request changed identity or reused an obsolete version",
    )
    await host.notify("item/fileChange/patchUpdated", **address, changes=[patch("invalid") | {"kind": {}}])
    invalid = await wait_patch(w, lambda p: p.get("contextIncomplete"))
    check("accept" not in invalid["options"] and "diff" not in invalid, "invalid patch reused old content")
    await host.notify("item/fileChange/patchUpdated", **address, changes=[patch("字" * 93000)])
    too_large = await wait_patch(w, lambda p: p.get("contextIssue") == "oversize")
    check("accept" not in too_large["options"] and "diff" not in too_large, "oversized patch")
    await host.notify("item/fileChange/patchUpdated", **address, changes=[patch("fresh")])
    valid = await wait_patch(w, lambda p: p.get("diff", "").endswith("fresh"))
    check(valid["contextVersion"] != newer["contextVersion"], "older context revived")
    for i in range(5):
        await host.notify(
            "item/started",
            turnId="current",
            item=item(f"other-{i}", "commandExecution", command="fixture", cwd="/example"),
        )
    await host.notify("serverRequest/resolved", requestId=401)
    await pending_items(w, 0)
    await host.primary.send(
        json.dumps(
            dict(id=402, method="item/fileChange/requestApproval", params=dict(threadId=ACTIVE, **address))
        )
    )
    (replacement,) = await pending_items(w, 1)
    check(
        replacement["key"] != valid["key"]
        and "accept" not in replacement["options"]
        and not replacement.get("diff"),
        "resolved evidence leaked into a later request",
    )


if __name__ == "__main__":
    main(__doc__, Pressure, tiers, revisions)
