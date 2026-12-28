"""P3-01 account-scoped lifecycle, synthetic transport only."""

from uuid import uuid4
from rust_diff import check
from rust_fixture import ACTIVE, SAVED, eventually, success
from test_rust_active_catalog import Directory, FIRST, LAST, main


class Management(Directory):
    mode = ""
    archives = frozenset()

    async def rpc(self, ws, method, params):
        if method == "thread/list" and "ancestorThreadId" in params:
            check(params["currentAccountOnly"] and params["ancestorThreadId"] == SAVED, "ancestry scope")
            if params["archived"] or not self.mode:
                return {"data": []}
            if params.get("cursor"):
                return {"data": [{}]} if self.mode == "broken" else {"data": [], "nextCursor": "again"}
            child = self.meta(FIRST) | {
                "parentThreadId": LAST if self.mode == "foreign" else SAVED,
                "name": self.private,
                "status": {"type": "active", "activeFlags": []},
            }
            return {"data": [child], "nextCursor": "again" if self.mode in ("loop", "broken") else None}
        if method == "thread/list" and "attachedToThreadId" in params:
            check(params["currentAccountOnly"] and params["useStateDbOnly"], "attachment scope")
            return {"data": []}
        if method == "thread/list" and params.get("archived"):
            check(params["currentAccountOnly"], "preference archive check")
            return {"data": [self.meta(i) for i in params.get("includedThreadIds", []) if i in self.archives]}
        if method == "thread/delete":
            check(params == {"threadId": SAVED}, "unexpected delete")
            self.saved.remove(SAVED)
            self.loaded.discard(SAVED)
            await self.emit("thread/deleted", threadId=SAVED)
            return {}
        return await super().rpc(ws, method, params)


def body(h):
    return {"connectionEpoch": h.epoch, "operationId": str(uuid4())}


async def resume(h):
    h.loaded.add(SAVED)
    path = f"{h.base}/threads/{SAVED}/resume"
    for _ in range(2):
        check(success(await h.client.post(path, json=body(h)))["state"] == "confirmed", "manual attach")
    check(h.attached().count(SAVED) == 1, "duplicate subscription")
    await h.active({ACTIVE, SAVED})


async def removal(h):
    path = f"{h.base}/threads/{SAVED}"
    prefs = h.base + "/preferences"
    original = success(await h.client.get(prefs))
    pinned = success(
        await h.client.patch(
            prefs,
            json=dict(
                connectionEpoch=h.epoch,
                scope=original["scope"],
                revision=original["revision"],
                data={"pins": [ACTIVE, SAVED]},
            ),
        )
    )

    async def inspect():
        return success(await h.client.get(path + "/delete-diagnostics", params={"epoch": h.epoch}))

    async def delete(data):
        return success(await h.client.request("DELETE", path, json=data))

    mismatch = await h.client.request("DELETE", path, json=body(h) | {"confirmId": ACTIVE})
    check(mismatch.status_code == 422, "wrong confirmation")
    for h.mode in ("foreign", "broken", "loop", "related"):
        view = await inspect()
        expected = ("active_references", 1) if h.mode == "related" else ("unverifiable", None)
        check((view["reason"], view["activeReferenceCount"]) == expected, "invalid diagnostics")
        if h.mode != "related":
            check(not view["items"] and h.private not in str(view), "unverified data exposed")
        refused = await delete(body(h) | {"confirmId": SAVED})
        check(
            refused["state"] == "rejected" and refused["deleteBlock"]["reason"] == expected[0],
            "delete refusal",
        )
    check(not h.calls("thread/delete"), "unsafe delete")
    h.mode = ""
    check((await inspect())["activeReferenceCount"] == 0, "missing zero proof")
    data = body(h) | {"confirmId": SAVED}
    confirmed = await delete(data)
    check(confirmed["state"] == "confirmed" and confirmed == await delete(data), "delete receipt")
    check(len(h.calls("thread/delete")) == 1, "repeated delete")

    async def cleaned():
        row = success(await h.client.get(prefs))
        return row if row["data"]["pins"] == [ACTIVE] else None

    check((await eventually(cleaned))["revision"] == pinned["revision"] + 1, "cleanup exactly once")
    await h.active({ACTIVE})


if __name__ == "__main__":
    main({f.__name__: f for f in (resume, removal)}, Management)
