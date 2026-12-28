"""P2-04. In-flight native callbacks, failed attachment and user clocks over isolated TLS."""

import asyncio
import json
from uuid import uuid4

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, TURN, approval, eventually, question, success
from test_rust_active_catalog import Directory, main


def user(ident, **fields):
    return {"id": ident, "type": "userMessage", "content": [{"type": "text", "text": ident}], **fields}


async def notify(ws, method, **params):
    await ws.send(json.dumps({"method": method, "params": {"threadId": SAVED, **params}}))


async def ask(ws, request):
    request["params"]["threadId"] = SAVED
    await ws.send(json.dumps(request))


async def control(h):
    return success(await h.client.get(h.base + "/threads/" + SAVED + "/control"))


async def callbacks(h):
    h.loaded.add(SAVED)
    async with h.hold("thread/resume", h.scan()) as task:
        socket, _ = h.held[0]
        await ask(socket, approval())
        await notify(socket, "thread/name/updated", threadName="early name")
        await notify(socket, "turn/started", turn={"id": TURN, "status": "inProgress", "items": []})

        async def appeared():
            result = await control(h)
            thread = result["thread"]
            check(
                result["attachmentPending"] and not thread["attached"] and not result["inputVersion"],
                "unverified attachment allowed input",
            )
            check(
                thread["title"] != "early name" and not thread["activeTurnId"], "early notification escaped"
            )
            return thread["pendingKeys"] if thread["pendingCount"] == 1 else None

        first = await eventually(appeared)
        await notify(socket, "serverRequest/resolved", requestId=42)
        await ask(socket, question())

        async def replaced():
            keys = await appeared()
            return keys if keys and keys != first else None

        remaining = await eventually(replaced)
        check(not task.done(), "resume response already released")
        await h.release()
        await task
    result = await control(h)
    thread = result["thread"]
    check(
        thread["attached"]
        and not result["attachmentPending"]
        and thread["pendingKeys"] == remaining
        and not thread["activeTurnId"]
        and thread["title"] == h.meta(SAVED)["name"],
        "stale replay after resume",
    )
    await notify(socket, "serverRequest/resolved", requestId=question()["id"])

    async def resolved():
        return (await control(h))["thread"]["canSend"]

    await eventually(resolved)


async def retry(h):
    h.loaded.add(SAVED)
    async with h.hold("thread/resume", h.scan()) as task:
        socket, _ = h.held[0]
        await ask(socket, approval())
        await notify(socket, "item/completed", turnId=TURN, item=user("prior", startedAtMs=150100))
        await h.release(fail=True)
        await task
    failed = await control(h)
    row = failed["thread"]
    check(
        not failed["attachmentPending"]
        and not row["attached"]
        and not failed["inputVersion"]
        and row["pendingCount"] == 1
        and row["lastInputAt"] == 150.1
        and row["attachNote"] == "尚未能订阅实时记录；新会话首次消息落盘后会自动重试。"
        and h.private not in json.dumps(row),
        "failed attach lost its verified row or events",
    )
    await h.active({ACTIVE, SAVED}, complete=False)
    await h.scan()
    check(h.attached().count(SAVED) == 1, "second resume during cooldown")
    await asyncio.sleep(5.1)
    before = len(h.calls("thread/read"))
    await h.scan()
    check(
        any(p["threadId"] == SAVED for p in h.calls("thread/read")[before:]), "retry without fresh metadata"
    )
    row = (await control(h))["thread"]
    check(
        row["attached"]
        and not row["attachNote"]
        and row["pendingKeys"] == failed["thread"]["pendingKeys"]
        and row["lastInputAt"] == 150.1,
        "retry lost pending identity or clock",
    )
    await h.scan()
    check(h.attached().count(SAVED) == 2, "unexpected number of attempts")


async def no_page(h):
    # Older servers return no initial page. An ordinary turns/list rejection
    # must not be mistaken for a confirmed, still-empty conversation.
    for empty in [False, True]:
        h.loaded.add(SAVED)
        async with h.hold("thread/resume", h.scan()) as task:
            socket, payload = h.held.pop()
            frame = json.loads(payload)
            del frame["result"]["initialTurnsPage"]
            h.block = "thread/turns/list"
            await socket.send(json.dumps(frame))
            await h.wait(1)
            if empty:
                socket, payload = h.held.pop()
                error = {
                    "code": -32600,
                    "message": f"thread {SAVED} is not materialized yet; thread/turns/list is unavailable before first user message",
                }
                await socket.send(json.dumps({"id": json.loads(payload)["id"], "error": error}))
            else:
                await h.release(fail=True)
            result = await task
        row = (await control(h))["thread"]
        check(
            row["attached"] is empty
            and bool(row["attachNote"]) is not empty
            and result["unreadable"] == int(not empty),
            "turns refusal classification",
        )
        h.loaded.remove(SAVED)
        await h.scan()


async def explicit(h):
    h.loaded.add(SAVED)
    async with h.hold("thread/resume", h.scan()) as task:
        await h.release(fail=True)
        result = await task
    check(result["unreadable"] == 1, "unattached row reported complete")
    op = {"operationId": str(uuid4()), "connectionEpoch": h.epoch}
    response = success(await h.client.post(h.base + "/threads/" + SAVED + "/resume", json=op))
    check(
        response["state"] == "confirmed" and h.attached().count(SAVED) == 2,
        "explicit restore blocked by automatic cooldown",
    )
    check((await control(h))["thread"]["attached"], "explicit restore did not attach")


async def closed(h):
    h.loaded.add(SAVED)
    async with h.hold("thread/resume", h.scan()) as task:
        socket, _ = h.held[0]
        await ask(socket, approval())
        await notify(socket, "item/completed", turnId=TURN, item=user("discard", startedAtMs=170000))
        h.loaded.remove(SAVED)
        await notify(socket, "thread/closed")
        await h.release()
        await task
    await h.active({ACTIVE})
    h.loaded.add(SAVED)
    await h.scan()
    row = (await control(h))["thread"]
    check(
        row["attached"]
        and not row["pendingCount"]
        and row["lastInputAt"] is None
        and h.attached().count(SAVED) == 2,
        "old callback crossed thread removal",
    )


async def quarantine(h):
    await h.broadcast(approval())
    route = h.base + "/threads/" + ACTIVE + "/control"

    async def pending():
        return success(await h.client.get(route))["thread"]["pendingCount"] == 1

    await eventually(pending)
    h.bad = True
    await h.scan()
    hidden = success(await h.client.get(route))
    check(not hidden["inputVersion"] and not hidden["thread"]["pendingCount"], "stale hint accessible")
    hints = success(await h.client.get(h.base + "/pending"))
    check(not hints["complete"] and len(hints["items"]) == 1, "quarantine needs an incomplete hint")
    hint = hints["items"][0]
    check(
        hint["threadId"] == ACTIVE
        and hint["title"] == "会话待核验"
        and hint["pendingCount"] == 1
        and hint["pendingUncertain"]
        and hint["blockingAttention"]
        and not hint["pendingKeys"]
        and not hint["attached"],
        "quarantined title or answer keys disclosed",
    )
    await h.emit("serverRequest/resolved", requestId=42)
    h.bad = False
    await h.scan()
    restored = success(await h.client.get(route))
    check(
        restored["inputVersion"] and not restored["thread"]["pendingCount"] and h.attached() == [ACTIVE],
        "stale resolution lost",
    )
    await h.broadcast(question())
    await eventually(pending)
    h.bad = True
    await h.scan()
    await asyncio.sleep(31)
    check(not success(await h.client.get(h.base + "/pending"))["items"], "expired hint retained")
    h.bad = False
    await h.scan()
    row = success(await h.client.get(route))["thread"]
    check(
        row["attached"] and row["pendingCount"] == 0 and h.attached() == [ACTIVE, ACTIVE],
        "expired pending resurrected",
    )


async def strict(h):
    op = {"operationId": str(uuid4()), "connectionEpoch": h.epoch}
    async with h.hold(
        "thread/resume", h.client.post(h.base + "/threads/" + SAVED + "/resume", json=op)
    ) as task:
        await h.release(fail=True)
        response = await task
    check(
        response.status_code == 200 and success(response)["state"] == "unknown",
        ("strict refusal", response.status_code, response.json().get("state")),
    )
    check(h.attached().count(SAVED) == 1, "strict refusal replayed")


async def clock(h):
    async def row(label):
        await h.emit("thread/name/updated", threadName=label)

        async def changed():
            result = (await h.active({ACTIVE}))[0]
            return result if result["title"] == label else None

        return await eventually(changed)

    await h.emit(
        "turn/started",
        turn={"id": "second", "status": "inProgress", "startedAt": 1010, "items": [user("first")]},
    )
    check((await row("fallback"))["lastInputAt"] == 1010, "turn fallback")
    await h.emit(
        "item/completed",
        turnId="second",
        item=user("additional", startedAtMs=1010100, completedAtMs=1200000),
        startedAtMs=1100123,
    )
    check((await row("envelope"))["lastInputAt"] == 1100.123, "steer envelope")
    await h.emit("item/completed", turnId="second", item=user("additional"), completedAtMs=1250000)
    await h.emit("item/completed", turnId="second", item=user("late", startedAtMs=123))
    check((await row("duplicate"))["lastInputAt"] == 1100.123, "late duplicate changed start time")
    await h.emit("item/completed", turnId="second", item=user("last"), completedAtMs=1200100)
    await h.emit("item/agentMessage/delta", turnId="second", itemId="reply", delta="message")
    await h.emit(
        "item/completed",
        turnId="second",
        item={"id": "tool", "type": "commandExecution", "command": "pwd", "completedAtMs": 1500000},
    )
    await h.emit(
        "turn/completed",
        turn={"id": "second", "status": "completed", "startedAt": 1010, "completedAt": 1300, "items": []},
    )
    final = await row("done")
    check(final["lastInputAt"] == 1200.1 and final["updatedAt"] == 1300, "mixed activity and input clocks")


if __name__ == "__main__":
    main(
        {f.__name__: f for f in [callbacks, retry, no_page, explicit, strict, closed, clock, quarantine]},
        Directory,
    )
