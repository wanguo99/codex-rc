"""F16-070. Retry a verified subscription with live facts and a sparse new snapshot."""

import asyncio

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, TURN, approval, success
from test_rust_active_catalog import Directory, main
from test_rust_attachment_order import ask, control, notify, user


class Retry(Directory):
    def meta(self, thread):
        row = super().meta(thread)
        if thread == SAVED and thread in self.loaded and self.view != "empty":
            row["status"] = dict(type="active", activeFlags=[])
        return row

    async def rpc(self, ws, method, params):
        if params.get("threadId") == SAVED:
            key = "different" if self.view == "other" else TURN
            items = [user("same"), dict(id="answer", type="agentMessage", text="new snapshot")]
            if method == "thread/resume":
                head = dict(id=key, status="inProgress", items=items)
                page = dict(data=[] if self.view == "empty" else [head])
                return dict(thread=self.meta(SAVED), initialTurnsPage=page)
            if method == "thread/turns/list":
                return dict(
                    data=[] if self.view == "empty" else [dict(id=key, status="inProgress", items=[])]
                )
            if method == "thread/items/list":
                return dict(data=[dict(turnId=key, item=item) for item in reversed(items)])
        return await super().rpc(ws, method, params)


async def subscribe(h, *, replace=False):
    h.loaded.add(SAVED)
    async with h.hold("thread/resume", h.scan()) as task:
        ws, _ = h.held[0]
        await ask(ws, approval())
        await notify(ws, "turn/started", turn=dict(id=TURN, status="inProgress", items=[]))
        await notify(
            ws, "item/completed", turnId=TURN, item=user("same", clientId="fixture-echo", startedAtMs=2100)
        )
        await notify(
            ws,
            "item/completed",
            turnId=TURN,
            item=dict(id="answer", type="agentMessage", text="old body", completedAtMs=2700),
        )
        await notify(ws, "model/rerouted", turnId=TURN, toModel="observed")
        await notify(ws, "error", turnId=TURN, willRetry=True, error=dict(message="Reconnecting... 2/5"))
        await h.release(fail=True)
        await task
    state = await control(h)
    first = state["thread"]
    check(
        not first["attached"] and not state["inputVersion"] and first["pendingCount"] == 1,
        "refusal did not grant input",
    )
    check(first["lastInputAt"] == 2.1, "independent input clock")
    if replace:
        h.loaded.remove(SAVED)
        await notify(ws, "thread/closed")
        await h.scan()
        await h.active({ACTIVE})
        h.loaded.add(SAVED)
    else:
        await asyncio.sleep(5.1)
    await h.scan()
    state = await control(h)
    row = state["thread"]
    check(row["attached"] and not row["attachNote"], "retry did not attach")
    check("old body" not in str(row), "replayed message body")
    if replace:
        check(not row["pendingKeys"] and not row.get("lastInputAt"), "replacement inherited old state")
    else:
        check(
            row["pendingKeys"] == first["pendingKeys"] and row["lastInputAt"] == 2.1, "pending or input lost"
        )
    check(h.attached() == sorted([ACTIVE, SAVED, SAVED]), "unexpected native attachment")
    page = success(await h.client.get(h.base + "/threads/" + SAVED + "/transcript"))
    check(len(h.calls("thread/resume")) == 3 and not h.calls("thread/start"), "read caused native write")
    return row, page["turns"]


async def same(h):
    row, (turn,) = await subscribe(h)
    prompt, answer = turn["items"]
    check(row.get("actualModel") == turn.get("actualModel") == "observed", "same turn routing")
    check(prompt.get("clientId") == "fixture-echo" and prompt.get("startedAtMs") == 2100, "prompt echo")
    check(answer["text"] == "new snapshot" and answer.get("completedAtMs") == 2700, "reply time")
    check(row.get("lastMessageAt") == 2.7, "display time")


async def distinct(h):
    row, (turn,) = await subscribe(h, replace=h.view == "replaced")
    check(not row.get("actualModel") and not turn.get("actualModel"), "routing crossed scope")
    prompt, answer = turn["items"]
    check(not prompt.get("clientId") and prompt.get("startedAtMs") is None, "prompt crossed scope")
    check(answer.get("completedAtMs") is None and answer["text"] == "new snapshot", "reply crossed scope")


async def other(h):
    await distinct(h)


async def replaced(h):
    await distinct(h)


async def empty(h):
    row, turns = await subscribe(h)
    check(not turns and not row.get("activeTurnId") and not row.get("actualModel"), "stale turn")
    check(not row.get("lastMessage") and not row.get("lastAgentVersion"), "stale preview")


if __name__ == "__main__":
    main({fn.__name__: fn for fn in [same, other, empty, replaced]}, Retry)
