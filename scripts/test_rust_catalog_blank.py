"""F09-040. A confirmed blank thread has a sorting hint, never a synthetic message clock."""

from time import time
from uuid import uuid4

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, TURN, eventually, success
from test_rust_active_catalog import FIRST, main
from test_rust_scan_supervision import Supervisor


class Blank(Supervisor):
    def meta(self, thread):
        # All rows, including the previously indexed ones, have a native
        # creation date. Only a local, confirmed blank earns a sorting hint.
        return super().meta(thread) | {"createdAt": 100, "updatedAt": 200}


async def history(h):
    return success(await h.client.get(h.base + "/threads"))["threads"]


async def indexed(h):
    rows = await history(h)
    check({row["id"] for row in rows} == {ACTIVE, SAVED}, "expected active and indexed history")
    check(all(row["initialCreatedAt"] is None for row in rows), "native createdAt promoted to blank hint")
    check(h.attached() == [ACTIVE], "historical lookup woke a thread")


async def create(h):
    body = {"operationId": str(uuid4()), "connectionEpoch": h.epoch, "cwd": h.cwd}
    before = time()
    receipt = success(await h.client.post(h.base + "/threads", json=body))
    after = time()
    check(receipt["state"] == "confirmed" and receipt["threadId"] == FIRST, "confirmed empty thread")
    row = await live(h)
    hint = row.get("initialCreatedAt")
    check(hint is not None and before <= hint <= after, "blank hint is not the service confirmation time")
    empty(row, hint)
    return hint


async def live(h):
    return next(row for row in await h.active({ACTIVE, FIRST}) if row["id"] == FIRST)


def empty(row, hint):
    check(row["attached"] and row["initialCreatedAt"] == hint, "lost blank hint")
    check(
        all(
            row[field] is None
            for field in ("lastInputAt", "lastMessageAt", "lastMessage", "lastAgentVersion")
        ),
        "invented blank message or input time",
    )


async def first_input(h):
    hint = await create(h)
    for materialized in (False, True):
        if materialized:
            h.saved.add(FIRST)
        await h.scan()
        empty(await live(h), hint)
        empty(next(row for row in await history(h) if row["id"] == FIRST), hint)
    # A notification from the synthetic terminal, never a Web write.
    stamp = int(time() * 1000)
    await h.emit(
        "item/completed",
        threadId=FIRST,
        turnId=TURN,
        startedAtMs=stamp,
        item={"type": "userMessage", "id": "one", "content": [{"type": "text", "text": "first input"}]},
    )

    async def received():
        row = await live(h)
        return row if row.get("lastMessage") else None

    active = await eventually(received)
    listed = next(row for row in await history(h) if row["id"] == FIRST)
    for row in (active, listed):
        check(
            row["initialCreatedAt"] is None and row["lastInputAt"] == row["lastMessageAt"] == stamp / 1000,
            "creation hint outlived first input",
        )
        check(row["lastMessage"] == {"role": "user", "preview": "first input"}, "first user preview")
    check(h.attached() == [ACTIVE] and len(h.calls("thread/start")) == 1, "duplicate creation or resume")


async def activity(h):
    await create(h)
    await h.emit(
        "turn/started",
        threadId=FIRST,
        turn={"id": TURN, "status": "inProgress", "startedAt": time(), "items": []},
    )

    async def started():
        row = await live(h)
        return row if row["status"] == "active" else None

    row = await eventually(started)
    check(row["initialCreatedAt"] is None, "populated turn still treated as blank")
    check(
        row["lastInputAt"] is None and row["lastMessageAt"] is None and row["lastMessage"] is None,
        "turn start counted as a message",
    )


if __name__ == "__main__":
    main({fn.__name__: fn for fn in (indexed, first_input, activity)}, Blank)
