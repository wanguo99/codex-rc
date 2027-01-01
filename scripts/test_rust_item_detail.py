"""P2-06 H094. Read only exact persisted text via a disposable private history channel."""

import asyncio

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, success
from test_rust_history_continuation import Continuation, main
from test_rust_history_pages import item, page
from test_rust_reading_position import refused

DETAIL = "thread/items/read"
TURN = "轮🙂" * 64
TEXT = "文🙂e\u0301" * 7501
LONG = "评🙂e\u0301" * 30000 + "尾"
CALLS = {
    "large": item("large", "commandExecution", command="example", aggregatedOutput=LONG),
    "agent": item("agent", text=TEXT),
    "user": item(
        "user",
        "userMessage",
        content=[
            dict(type="text", text="start"),
            dict(type="image", url="hidden"),
            dict(type="localImage", path="hidden"),
            dict(type="text", text="end"),
        ],
    ),
    "plan": item("plan", "plan", text="next"),
    "command": item("command", "commandExecution", command="example", aggregatedOutput=TEXT),
    "patch": item(
        "patch",
        "fileChange",
        changes=[dict(path="first", diff="+first"), dict(path="second", diff="-second")],
    ),
    "tool": item(
        "tool", "mcpToolCall", server="中" * 101, tool="🙂" * 101, arguments="hidden", result="hidden"
    ),
    "reason": item("reason", "reasoning", text="hidden"),
}


class Detail(Continuation):
    async def rpc(self, ws, method, p):
        if method != DETAIL:
            return await super().rpc(ws, method, p)
        check(ws in self.readers and ws is not self.primary, "verified history socket only")
        (ident,) = p["itemIds"]
        check(p == dict(threadId=ACTIVE, turnId=TURN, itemIds=[ident]), "only scoped native IDs")
        if ident in ("disconnect", "oversize"):
            await ws.close(code=1009 if ident == "oversize" else 1011)
            return {}
        if ident == "pending":
            self.pause.set()
            await self.gate.wait()
            return page(TURN, [item(ident, text=self.private)])
        rows = page("other", [item(ident, text="hidden")])["data"]
        rows.extend(page(TURN, [item("wrong", text="hidden")])["data"])
        if ident in CALLS:
            rows.extend(page(TURN, [CALLS[ident]])["data"])
        return {"data": rows}


def url(w, name="agent", thread=ACTIVE):
    return w.thread(thread) + "/items/" + name


async def read(w, name="agent", **params):
    return await w.owner.get(url(w, name), params={"turnId": TURN, **params})


async def fields(w):
    for name, field, expected in [
        ("user", "text", "start\n[image]\n[localImage]\nend"),
        ("plan", "text", "next"),
        ("command", "text", "example"),
        ("patch", "text", "first\nsecond"),
        ("patch", "output", "+first\n-second"),
        ("tool", "text", "中" * 100 + "/" + "🙂" * 100),
        ("agent", "text", TEXT),
        ("command", "output", TEXT),
    ]:
        for offset in (0, 1, 30000, 10000000) if expected == TEXT else (0,):
            data = success(await read(w, name, field=field, offset=offset))
            end = offset + 30000
            check(
                data
                == dict(
                    text=expected[offset:end],
                    totalLength=len(expected),
                    nextOffset=end if end < len(expected) else None,
                ),
                ("exact public field", name, field, offset),
            )
    offset = 0
    for client in (w.owner, w.peer, w.owner, w.peer, w.owner):
        page_data = success(
            await client.get(url(w, "large"), params=dict(turnId=TURN, field="output", offset=offset))
        )
        end = offset + 30000
        check(
            page_data
            == dict(
                text=LONG[offset:end], totalLength=len(LONG), nextOffset=end if end < len(LONG) else None
            ),
            "complete five-page output",
        )
        offset = end
    chunks = await asyncio.gather(*(read(w, "command", field="output", offset=n) for n in (1, 30000)))
    for n, chunk in zip((1, 30000), chunks, strict=True):
        check(
            success(chunk)
            == dict(text=TEXT[n : n + 30000], totalLength=len(TEXT), nextOffset=30001 if n == 1 else None),
            "offsets are independent",
        )
    for name, field in [("absent", "text"), ("reason", "text"), ("tool", "output"), ("agent", "output")]:
        refused(await read(w, name, field=field), 404)
    prior = len(w.host.calls(DETAIL))
    for bad in (
        {},
        {"turnId": ""},
        {"turnId": TURN + "x"},
        {"offset": -1},
        {"offset": 10000001},
        {"field": "images"},
        {"archived": "bad"},
        {"images": "bad"},
    ):
        params = {} if not bad else {"turnId": TURN, **bad}
        refused(await w.owner.get(url(w), params=params), 422, "INVALID_REQUEST")
    refused(await w.owner.get(url(w, thread=SAVED), params=dict(turnId=TURN, archived=True)), 404)
    w.host.saved.remove(ACTIVE)
    refused(await read(w), 404)
    check(len(w.host.calls(DETAIL)) == prior, "invalid or invisible requests reached native detail")
    check(success(await read(w, archived="1"))["text"] == TEXT[:30000], "archived view")
    check(not w.host.calls("thread/items/list") and not w.host.loaded, "independent read only")


async def attached(w):
    async with asyncio.timeout(8):
        while (
            not w.host.calls("thread/resume")
            or not success(await w.owner.get(w.thread() + "/control"))["thread"]["attached"]
        ):
            await asyncio.sleep(0.05)
    # Workbench discovery can rescan at any time. The live read must not
    # depend on a state-DB lookup, but the account scan must still see its root.
    before = len(w.host.calls("thread/list"))
    check(success(await read(w))["text"] == TEXT[:30000], "live membership")
    check(
        not any(p.get("useStateDbOnly") for p in w.host.calls("thread/list")[before:]),
        "attached detail fell back to the saved catalog",
    )
    w.host.archive.clear()
    refused(await read(w, archived=True), 404)
    # Removing the root from the current account is a separate authorization
    # transition. Wait for discovery to commit it before checking rejection.
    w.host.saved.remove(ACTIVE)
    check(success(await w.owner.post(w.base + "/scan"))["total"] == 0, "root still visible")
    refused(await read(w), 404)
    check(
        len(w.host.calls(DETAIL)) == 1 and len(w.host.calls("thread/resume")) == 1,
        "live grant leaked into archive or survived removal",
    )


async def failures(w):
    for name, status, code, detail in [
        ("oversize", 409, "HTTP_409", "单条历史内容超过读取上限，请在原终端查看。"),
        ("disconnect", 503, "TARGET_READ_UNAVAILABLE", "消息详情读取连接暂时不可用，请稍后重试。"),
    ]:
        before = len(w.host.calls(DETAIL))
        response = await read(w, name)
        refused(response, status, code)
        check(response.json()["detail"] == detail and "text" not in response.json(), ("safe error", name))
        check(len(w.host.calls(DETAIL)) == before + 1, "failed read replayed")
        check(success(await read(w, "plan"))["text"] == "next", "new private channel")
    check(len(w.host.readers) == 3 and len(w.host.auth) == 1, "same SSH, retired only failed channels")
    before = len(w.host.calls(DETAIL))
    response = await read(w, "disconnect", images=True)
    refused(response, 503, "TARGET_READ_UNAVAILABLE")
    check(
        response.json()["detail"] == "图片预览读取连接暂时不可用，请稍后重试。"
        and w.host.private not in response.text,
        "preview failure label",
    )
    check(len(w.host.calls(DETAIL)) == before + 1 and len(w.host.auth) == 1, "preview retry")


async def revoke(w):
    pending = asyncio.create_task(w.peer.get(url(w, "pending"), params=dict(turnId=TURN)))
    try:
        await asyncio.wait_for(w.host.pause.wait(), 6)
        check(not success(await w.peer.post("auth/logout"))["authenticated"], "device logged out")
        w.host.gate.set()
        result = await pending
        refused(result, 403)
        check(w.host.private not in result.text and "text" not in result.json(), "late text escaped")
        check(success(await read(w, "plan"))["text"] == "next", "owner retained access")
    finally:
        w.host.gate.set()
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


if __name__ == "__main__":
    main(
        __doc__, Detail, {f.__name__: f for f in (fields, attached, failures, revoke)}, live_scenario=attached
    )
