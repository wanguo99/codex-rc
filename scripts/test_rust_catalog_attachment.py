"""P2-05 F09: attach barriers, item timestamps and verified off-page pins."""

import asyncio
import json
from time import monotonic
from uuid import uuid4

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, TURN, approval, success
from test_rust_active_catalog import FIRST, LAST, Directory, main

USER = {"id": "input", "type": "userMessage", "content": [{"type": "text", "text": "Follow up"}]}
AGENT = {"id": "answer", "type": "agentMessage", "text": "first"}
TOOL = {"id": "job", "type": "commandExecution", "status": "completed", "completedAtMs": 95000}


class Attachment(Directory):
    stale_pin = False

    async def rpc(self, ws, method, params):
        if self.view == "budget" and method == "thread/resume" and params["threadId"] != ACTIVE:
            head = {"id": TURN, "status": "completed", "itemsView": "notLoaded", "items": []}
            return {"thread": self.meta(params["threadId"]), "initialTurnsPage": {"data": [head]}}
        if self.view == "barriers" and params.get("threadId") == SAVED:
            if method == "thread/resume":
                self.primary = ws
                return {"thread": self.meta(SAVED)}
            if method == "thread/turns/list":

                async def event(key, **data):
                    await self.primary.send(
                        json.dumps({"method": key, "params": {"threadId": SAVED, **data}})
                    )

                await event("thread/name/updated", name="After resume")
                await event(
                    "thread/status/changed", status={"type": "active", "activeFlags": ["waitingOnApproval"]}
                )
                await event("item/agentMessage/delta", turnId=TURN, itemId="answer", delta="first")
                request = approval()
                request["params"]["threadId"] = SAVED
                await self.primary.send(json.dumps(request))
                await event("serverRequest/resolved", requestId=42)
                return {"data": [{"id": TURN, "status": "inProgress", "items": [AGENT]}]}
            if method == "thread/items/read":
                params = {"threadId": SAVED, "turnId": TURN, "itemId": "answer", "delta": " second"}
                await self.primary.send(json.dumps({"method": "item/agentMessage/delta", "params": params}))
                return {"data": []}
        if self.view in {"timing", "missing", "failure"}:
            if method == "thread/resume":
                ident = params["threadId"]
                inline = self.view == "timing" and ident == SAVED
                items = [USER, AGENT, TOOL]
                if inline:
                    items = [USER | {"startedAtMs": 24000}, AGENT | {"completedAtMs": 44000}, TOOL]
                turn = {"id": TURN, "status": "completed", "startedAt": 10, "completedAt": 98, "items": items}
                return {"thread": self.meta(ident), "initialTurnsPage": {"data": [turn]}}
            if method == "thread/items/read":
                correct = [
                    {"turnId": TURN, "item": USER, "startedAtMs": 21500, "completedAtMs": 22000},
                    {"turnId": TURN, "item": AGENT, "startedAtMs": 30500, "completedAtMs": 31500},
                ]
                other = [
                    {"turnId": "different", "item": AGENT, "completedAtMs": 88000},
                    {"turnId": TURN, "item": USER | {"id": "different"}, "startedAtMs": 90000},
                ]
                return {"data": other if self.view == "missing" else correct + other}
        if self.view == "pins" and method == "thread/list" and params.get("archived"):
            return {"data": []}
        if self.stale_pin and method == "thread/read" and params["threadId"] == SAVED:
            return {"thread": self.meta(ACTIVE)}
        if self.view == "pins" and method == "thread/list" and "includedThreadIds" not in params:
            if params.get("cursor") == "more":
                return {"data": []}
            return {"data": [self.meta(ACTIVE)], "nextCursor": "more"}
        if self.view in {"clock", "search"} and method == "thread/items/list":
            ident = params["threadId"]
            if self.view == "clock":
                entries = [{"item": TOOL}, {"item": AGENT}, {"item": USER, "startedAtMs": 21000}]
                if ident == SAVED:
                    entries[1]["completedAtMs"] = 42300
                else:
                    entries.append({"item": AGENT | {"id": "prior"}, "completedAtMs": 2000})
                return {"data": [{"turnId": TURN, **entry} for entry in entries]}
            text = "reference " + ident if ident != LAST else "unrelated"
            item = AGENT | {"text": text}
            return {
                "data": [{"turnId": TURN, "item": item}],
                "nextCursor": None if params.get("cursor") else "more",
            }
        return await super().rpc(ws, method, params)


async def barriers(h):
    # Introduce this row after startup, so neither implementation has an
    # extra scan to refresh the original metadata after the buffered events.
    h.loaded.add(SAVED)
    await h.scan()
    check(h.attached() == sorted(h.loaded), "repeated native attachment")
    row = next(r for r in await h.active(h.loaded) if r["id"] == SAVED)
    check(row["attached"] and row["title"] == "After resume", "name after resume lost")
    check(row["flags"] == ["waitingOnApproval"] and row["pendingCount"] == 0, "status or resolved request")
    check(row["lastMessage"] == {"role": "agent", "preview": "first second"}, "duplicated or dropped text")
    hints = success(await h.client.get(h.base + "/pending"))["items"]
    check(all(not row["pendingKeys"] and not row["pendingCount"] for row in hints), "approval replay")


async def budget(h):
    # Stall every optional history response while allowing control traffic.
    # Four independent two-second waits must not exhaust a single scan.
    roots = {str(uuid4()) for _ in range(4)}
    h.saved.update(roots)
    h.loaded.update(roots)
    h.block = "thread/items/list"
    started = monotonic()
    try:
        result = await h.scan()
    finally:
        h.block = None
        h.held.clear()
    elapsed = monotonic() - started
    attempts = [p["threadId"] for p in h.calls("thread/items/list") if p["threadId"] in roots]
    check(3.7 < elapsed < 6 and len(set(attempts)) == len(attempts) == 2, "scan history budget")
    check(result["unreadable"] == 0 and h.attached() == sorted(h.loaded), "lost live subscription")
    check(all(row["attached"] for row in await h.active(h.loaded)), "partial history hid active rows")


async def timing(h):
    requests = h.calls("thread/items/read")
    check(
        requests == [{"threadId": ACTIVE, "turnId": TURN, "itemIds": ["answer", "input"]}],
        "newest reply/input only",
    )
    row = (await h.active({ACTIVE}))[0]
    check((row["lastInputAt"], row["lastMessageAt"]) == (21.5, 31.5), "reply/input timing")
    h.loaded.add(SAVED)
    await h.scan()
    current = next(r for r in await h.active(h.loaded) if r["id"] == SAVED)
    check((current["lastInputAt"], current["lastMessageAt"]) == (24, 44), "inline timing")
    check(h.calls("thread/items/read") == requests, "refetched known timestamps")


async def missing(h):
    check(len(h.calls("thread/items/read")) == 1, "missing timing lookup")
    row = (await h.active({ACTIVE}))[0]
    check(
        row["attached"] and row["lastMessageAt"] is None and row["lastInputAt"] == 10,
        "unrelated timing adopted",
    )


async def failure(h):
    check(len(h.calls("thread/items/read")) == 1, "missing timing lookup")
    h.loaded.add(SAVED)
    async with h.hold("thread/items/read", h.scan()) as request:
        await h.release(fail=True)
        result = await request
    check(not result["unreadable"] and result["total"] == 2, "timing error blocked attachment")
    row = next(r for r in await h.active(h.loaded) if r["id"] == SAVED)
    check(row["attached"] and row["lastMessageAt"] is None, "timing error fabricated clock")
    check(h.attached() == sorted(h.loaded), "retried resume after timestamp lookup")


async def pins(h):
    path = h.base + "/threads"
    original = success(await h.client.get(path))
    check([r["id"] for r in original["threads"]] == [ACTIVE] and original["nextCursor"], "fixture first page")
    endpoint = h.base + "/preferences"
    prefs = success(await h.client.get(endpoint))
    body = {
        "connectionEpoch": prefs["epoch"],
        "scope": prefs["scope"],
        "revision": prefs["revision"],
        "data": {"pins": [ACTIVE, SAVED]},
    }
    success(await h.client.patch(endpoint, json=body))

    async def page(loaded, stale=False):
        before = len(h.frames)
        data = success(await h.client.get(path))
        row = next((r for r in data["threads"] if r["id"] == SAVED), None)
        check(
            row and row["attached"] is loaded and (SAVED in data["loadedIds"]) is loaded, "off-page pin state"
        )
        check(data["nextCursor"], "supplement consumed pagination cursor")
        frames = h.frames[before:]
        extra = [
            f["params"]
            for f in frames
            if f.get("method") == "thread/list" and f["params"].get("includedThreadIds") == [SAVED]
        ]
        check(
            len(extra) == 1
            and extra[0]["currentAccountOnly"]
            and extra[0]["useStateDbOnly"]
            and not extra[0]["archived"],
            "pin scope",
        )
        reads = [f["method"] for f in frames if f.get("params", {}).get("threadId") == SAVED]
        check(reads == (["thread/read"] if stale else []), "unexpected pin lookup")
        # Opaque cursors need not have identical encodings. Each one must
        # advance to the native continuation of the original first page.
        following = success(await h.client.get(path, params={"cursor": data["nextCursor"]}))
        check(not following["threads"] and not following["nextCursor"], "incorrect pin continuation")

    await page(False)
    h.loaded.add(SAVED)
    await h.scan()
    await page(True)
    for params in ({"search": "filtered"}, {"cursor": original["nextCursor"]}):
        view = success(await h.client.get(path, params=params))
        check(SAVED not in {r["id"] for r in view["threads"]}, "pin outside first page")
    h.stale_pin = True
    check((await h.scan())["unreadable"] == 1, "stale pin not quarantined")
    await page(False, stale=True)
    h.stale_pin = False
    h.loaded.remove(SAVED)
    await h.scan()
    await page(False)


async def clock(h):
    h.saved.add(FIRST)

    async def lookup(ident, expected):
        data = success(await h.client.get(f"{h.base}/threads/{ident}/message-time"))
        check(
            data
            == {
                "lastMessageAt": expected,
                "lastInputAt": 21.0,
                "threadId": ident,
                "epoch": h.epoch,
                "targetId": h.base.split("/")[1],
            },
            "item clock-only projection",
        )

    await asyncio.gather(lookup(SAVED, 42.3), lookup(FIRST, None))
    check(h.attached() == [ACTIVE], "historical clock woke session")


async def search(h):
    h.saved.update({FIRST, LAST})
    ids = [SAVED, FIRST, LAST]
    success(await h.client.get(h.base + "/threads", params={"search": "reference"}))
    check(not any(p["threadId"] in ids for p in h.calls("thread/items/list")), "implicit history search")

    async def lookup(ident, cursor=None):
        body = {"query": "reference", "cursor": cursor}
        return success(await h.client.post(f"{h.base}/threads/{ident}/history-search", json=body))

    pages = await asyncio.gather(*(lookup(i) for i in ids))
    for ident, page in zip(ids, pages, strict=True):
        expected = [] if ident == LAST else ["reference " + ident]
        check([m["excerpt"] for m in page["matches"]] == expected and page["nextCursor"], "candidate result")
        next_page = await lookup(ident, page["nextCursor"])
        check(next_page["nextCursor"] is None and not next_page["limitReached"], "candidate continuation")
    check(h.attached() == [ACTIVE], "historical search woke session")


if __name__ == "__main__":
    cases = (barriers, budget, timing, missing, failure, pins, clock, search)
    main({fn.__name__: fn for fn in cases}, Attachment)
