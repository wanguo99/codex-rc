"""P2-05 F16: continuation, projection changes, attachment, search and bookmark recovery."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic
from unittest.mock import patch

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, approval, login, success, workbench
from test_rust_accounts import rotate
from test_rust_history_pages import History, ITEMS, TURNS, item, page, turn
from test_rust_reading_position import EMPTY, FIRST, MARK, SETTINGS, ReadingHost, Workspace, refused


def reply(name, **extra):
    return item(name, text=name, **extra)


class Continuation(History):
    def __init__(self, root, mode):
        super().__init__(root, mode)
        self.readers = set()
        self.primary = None
        self.attempts = []
        self.archive.add(ACTIVE)
        self.pause = asyncio.Event()
        self.gate = asyncio.Event()

    async def handle(self, ws):
        if self.mode in {"projection", "sync_race"}:
            # The existing gate withholds just one RPC reply; it keeps reading
            # the same socket so other HTTP readers can reach the peer.
            return await ReadingHost.handle(self, ws)
        return await super().handle(ws)

    async def rpc(self, ws, method, p):
        if method == "initialize":
            if p["capabilities"] == {"experimentalApi": True}:
                self.readers.add(ws)
            else:
                self.primary = ws
        if method == "thread/resume":
            if self.mode == "interrupted":
                await ws.send(json.dumps(approval()))
            return {
                "thread": self.meta(ACTIVE),
                "initialTurnsPage": {"data": [turn("synthetic-turn")], "nextCursor": "prior"},
            }
        if method == TURNS:
            if p.get("cursor"):
                return {"data": [turn("prior")]}
            return {"data": [turn("current")], "nextCursor": "prior"}
        if method == ITEMS:
            pos = p.get("cursor")
            target = p.get("turnId")
            if self.mode != "projection":
                check(ws in self.readers, "only the verified history channel may read items")
            self.attempts.append((ws, p))
            if self.mode in ("warm", "interrupted"):
                if target == "prior":
                    if self.mode == "interrupted":
                        await ws.close(code=1011)
                        return {}
                    return page(target, [reply("before", completedAtMs=1000)])
                if pos:
                    return page(
                        target,
                        [
                            reply("answer"),
                            item(
                                "prompt",
                                "userMessage",
                                content=[dict(type="text", text="prompt")],
                                startedAtMs=2000,
                            ),
                        ],
                    )
                return page(target, [reply("answer", completedAtMs=3000)], "more")
            if self.mode == "resume":
                if target == "prior":
                    return page(target, [reply("old")])
                offset = int(pos or 0)
                end = min(35, offset + p["limit"])
                return page(
                    target,
                    [reply(str(i)) for i in range(34 - offset, 34 - end, -1)],
                    str(end) if end < 35 else None,
                )
            if self.mode == "oversize" and target == "current":
                if not pos:
                    return page(target, [reply("answer")], "remaining")
                if p["limit"] > 2:
                    await ws.close(code=1009)
                    return {}
                return page(target, [reply("prompt")])
            if self.mode in ("wrong", "loop"):
                return page("other" if self.mode == "wrong" else target, [reply("bad")], "unchanged")
            if self.mode == "terms":
                result = page(
                    "one",
                    [
                        item(
                            "prompt",
                            "userMessage",
                            content=[dict(type="text", text="x" * 110 + "Cafe\u0301 .* hello" + "y" * 120)],
                        ),
                        item("prompt", "userMessage", content=[dict(type="text", text="Café .* hello")]),
                        item("plan", "plan", text="hello Café"),
                        item("tool", "commandExecution", command="hello Café .*"),
                    ],
                )
                result["data"][0]["startedAtMs"] = 2300
                result["data"][2]["completedAtMs"] = 3500
                return result
            if self.mode == "window":
                if pos == "20":
                    return page("later", [reply("match")])
                n = int(pos or 0)
                return page(
                    "tools",
                    [item(str(n + i), "commandExecution", command="match") for i in range(p["limit"])],
                    str(n + p["limit"]),
                )
            if self.mode == "limit":
                return page("later", [reply("nothing")], str(int(pos or 0) + 1))
            if self.mode == "slow":
                self.pause.set()
                await self.gate.wait()
                return page("later", [reply("late")])
            return page(target, [reply(target)])
        return await super().rpc(ws, method, p)


async def fetch(w, **params):
    return success(await w.owner.get(w.thread() + "/transcript", params=params))


async def archive(w):
    path = w.thread() + "/transcript"
    active = await fetch(w)
    await w.start()
    w.host.saved.remove(ACTIVE)
    refused(await w.peer.get(path), 404)
    refused(await w.peer.get(path, params=dict(archived=True, cursor=active["nextCursor"])), 409)
    old = await fetch(w, archived=True)
    prior = await fetch(w, archived=True, cursor=old["nextCursor"])
    check(prior["turns"][0]["id"] == "prior", "archive continuation")
    mark = MARK | {"block": 9}
    check(success(await w.write(0, mark, archived=True)) == dict(revision=1, mark=mark), "archive first mark")
    check(success(await w.write(1, None, archived=True)) == dict(revision=2, mark=None), "archive clear")
    w.host.saved.add(ACTIVE)
    refused(await w.peer.get(path, params=dict(cursor=old["nextCursor"])), 409)
    check(
        success(await w.read()) == FIRST
        and success(await w.read(archived=True)) == dict(revision=2, mark=None),
        "separate bookmarks",
    )
    check(not w.host.loaded, "both namespaces remain dormant")


async def projection(w):
    path = w.thread() + "/transcript"
    host = w.host
    host.block = TURNS
    requests = []

    async def begin(actor):
        req = asyncio.create_task(actor.get(path))
        requests.append(req)
        await host.wait(len(requests))

    try:
        await begin(w.owner)
        refused(await w.peer.get(path, params=dict(cursor="invalid")), 409)
        check(len(host.calls(TURNS)) == 1, "invalid cursor did not join or start a read")
        # The preference transaction advances the projection on the same
        # native connection. Wait for its receipt before the second read.
        prefs = success(await w.peer.get(w.base + "/preferences"))
        form = dict(
            scope=prefs["scope"],
            connectionEpoch=prefs["epoch"],
            revision=prefs["revision"],
            data=prefs["data"],
        )
        success(await w.peer.patch(w.base + "/preferences", json=form))
        await begin(w.peer)
        host.block = None
        await host.release(1)
        check(
            success(await requests[1])["turns"][0]["id"] == "current" and not requests[0].done(),
            "later revision completed independently",
        )
        await host.release()
        success(await requests[0])
    finally:
        host.block = None
        for req in requests:
            req.cancel()
        await asyncio.gather(*requests, return_exceptions=True)


async def attachment(w):
    host = w.host
    async with asyncio.timeout(8):
        while (
            not host.calls("thread/resume")
            or not success(await w.peer.get(w.thread() + "/control"))["thread"]["attached"]
        ):
            await asyncio.sleep(0.03)
        scope = dict(target=w.base.split("/")[-1], threadId=ACTIVE, epoch=w.query["epoch"])
        await w.socket.send(json.dumps(dict(type="transcript.subscribe", scope=scope, subscription=1)))
        while True:
            frame = json.loads(await w.socket.recv())
            if frame["type"] == "transcript.live":
                break
    turns = frame["turns"]
    if host.mode == "interrupted":
        pending = success(await w.peer.get(w.thread() + "/interactions"))["pending"]
        check(len(pending) == 1, "approval retained after interrupted history")
    else:
        check([t["id"] for t in turns] == ["prior", "synthetic-turn"], "ascending hydrated turns")
    items = turns[-1]["items"]
    check([x["id"] for x in items] == ["prompt", "answer"], "page order and overlap")
    check(items[0]["startedAtMs"] == 2000 and items[1]["completedAtMs"] == 3000, "message times")
    check(len(host.calls("thread/resume")) == 1 and len(host.calls(ITEMS)) == 3, "no replay")


async def resume(w):
    first = await fetch(w)
    check([int(x["text"]) for x in first["turns"][0]["items"]] == list(range(5, 35)), "first 30")
    check(not first.get("prefetchOlder"), "incomplete turn")
    rest = await fetch(w, cursor=first["nextCursor"])
    check([int(x["text"]) for x in rest["turns"][0]["items"]] == list(range(5)), "remaining five")
    check(all(p["turnId"] == "current" for p in w.host.calls(ITEMS)), "older turn not yet requested")
    older = await fetch(w, cursor=rest["nextCursor"])
    check(older["turns"][0]["id"] == "prior" and not older.get("nextCursor"), "turn boundary")


async def oversize(w):
    view = await fetch(w)
    check([i["id"] for i in view["turns"][0]["items"]] == ["prompt", "answer"], "whole resumed batch")
    replay = [(ws, p) for ws, p in w.host.attempts if p.get("cursor") == "remaining"]
    check([p["limit"] for ws, p in replay] == [16, 8, 4, 2], "reduce only failed continuation")
    check(
        len({ws for ws, p in replay}) == 4 and all(p | {"limit": 16} == replay[0][1] for ws, p in replay),
        "fresh channels, same position",
    )
    check((await fetch(w, cursor=view["nextCursor"]))["turns"][0]["id"] == "prior", "main channel survived")


async def rejected(w):
    refused(await w.owner.get(w.thread() + "/transcript"), 409)
    check(len(w.host.calls(ITEMS)) == (1 if w.host.mode == "wrong" else 2), "stop invalid stream")


async def search(w, query, **params):
    res = await w.owner.post(w.thread() + "/history-search", json=dict(query=query, **params))
    check("x-rc-stub" not in res.headers, "history search not implemented")
    return res


async def terms(w):
    hit = success(await search(w, "  CAFÉ .*  "))["matches"]
    check(
        len(hit) == 1 and hit[0]["excerpt"] == "x" * 100 + "Café .*" + " hello" + "y" * 94,
        "NFC literal and bounded excerpt",
    )
    check((hit[0]["role"], hit[0]["startedAtMs"]) == ("user", 2300), "user time")
    matches = success(await search(w, "  hello  CAFÉ  ", keywords=True, archived=True))["matches"]
    check(
        [v["itemId"] for v in matches] == ["prompt", "plan"] and matches[1]["completedAtMs"] == 3500,
        "keyword and plan",
    )
    check(not success(await search(w, "Café .+"))["matches"], "no regex")
    refused(await search(w, "   "), 409)
    refused(await search(w, "z" * 301), 422)


async def window(w):
    view = success(await search(w, "match"))
    check(
        not view["matches"] and view["scanned"] == 20 and view["nextCursor"],
        "unfinished tool-only first page",
    )
    check([p["limit"] for p in w.host.calls(ITEMS)] == [4, 16], "at most two native batches")
    next_page = success(await search(w, "match", cursor=view["nextCursor"]))
    check(
        next_page["matches"][0]["itemId"] == "match" and not next_page["nextCursor"], "explicit continuation"
    )


async def limit(w):
    cursor = None
    for n in range(1, 101):
        result = success(await search(w, "absent", cursor=cursor))
        cursor = result["nextCursor"]
        check(result["scanned"] == 1 and not result["matches"], "one sparse page")
        check(result["limitReached"] == (n == 100) and bool(cursor) == (n < 100), "bounded page count")
        if n == 1:
            refused(await search(w, "absent", cursor=cursor, archived=True), 409)
    check(len(w.host.calls(ITEMS)) == 100, "no extra native reads")


async def slow(w):
    start = monotonic()
    try:
        refused(await search(w, "slow"), 409)
        check(w.host.pause.is_set() and 7.5 <= monotonic() - start < 10, "eight-second search timeout")
    finally:
        w.host.gate.set()


async def bookmarks(w):
    check(success(await w.write(0, None)) == EMPTY, "initial clear is a no-op")
    # Close after headers. Reopen against another device without consuming a
    # write receipt, then ensure a stale retry cannot overwrite a newer mark.
    # The ordinary response validator would eagerly consume this particular body.
    with patch.dict(w.owner.event_hooks, response=[]):
        async with w.owner.stream(
            "PATCH", w.thread() + "/reading", params=w.query, json=dict(revision=0, mark=MARK)
        ) as reply:
            check(reply.status_code == 200 and not reply.is_stream_consumed, "unread receipt")
    check(success(await w.read()) == FIRST, "committed before reader left")
    second = MARK | {"block": 5}
    check(
        success(await w.write(1, second, actor=w.peer)) == dict(revision=2, mark=second),
        "other device advanced",
    )
    refused(await w.write(0, MARK), 409, "READING_POSITION_CHANGED")
    check(success(await w.read())["mark"] == second, "stale receipt did not rewind")
    for revision, enabled in enumerate((False, True)):
        success(
            await w.peer.put(
                "appearance", json=dict(revision=revision, settings=SETTINGS | {"syncReading": enabled})
            )
        )
        if not enabled:
            refused(await w.read(actor=w.owner), 409, "READING_SYNC_DISABLED")
            refused(await w.write(2, None), 409, "READING_SYNC_DISABLED")
    check(success(await w.read())["mark"] == second, "opt-out did not erase the mark")
    cleared = dict(revision=3, mark=None)
    check(
        success(await w.write(2, None)) == cleared and success(await w.write(3, None)) == cleared,
        "tail revision",
    )
    check(success(await w.write(3, MARK))["revision"] == 4, "scroll after tail")


async def sync_race(w):
    await w.start()
    # The former setting must not authorize a pending write that has yet
    # to complete the native membership check on the first device.
    host = w.host
    host.block = "membership"
    request = asyncio.create_task(w.write(1, MARK | {"block": 4}))
    try:
        await host.wait(1)
        success(
            await w.peer.put("appearance", json=dict(revision=0, settings=SETTINGS | {"syncReading": False}))
        )
        host.block = None
        await host.release()
        refused(await request, 409, "READING_SYNC_DISABLED")
    finally:
        host.block = None
        request.cancel()
        await asyncio.gather(request, return_exceptions=True)
    success(await w.peer.put("appearance", json=dict(revision=1, settings=SETTINGS | {"syncReading": True})))
    check(success(await w.read()) == FIRST, "in-flight scroll escaped the opt-out")
    choices = [MARK | {"block": i} for i in (6, 7)]
    replies = await asyncio.gather(w.write(1, choices[0]), w.write(1, choices[1], actor=w.peer))
    check(sorted(r.status_code for r in replies) == [200, 409], "exactly one scroll committed")
    winner = next(i for i, response in enumerate(replies) if response.status_code == 200)
    current = dict(revision=2, mark=choices[winner])
    refused(replies[1 - winner], 409, "READING_POSITION_CHANGED")
    check(success(replies[winner]) == current == success(await w.read()), "lost concurrent revision")


CASES = {
    c.__name__: c
    for c in (archive, projection, resume, oversize, terms, window, limit, slow, bookmarks, sync_race)
}
CASES.update(warm=attachment, interrupted=attachment, wrong=rejected, loop=rejected)


async def exercise(root, binary, dist, mode, host_type, scenario, *, live):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        host = host_type(root, mode)
        if live:
            host.loaded.add(ACTIVE)
        await stack.enter_async_context(host.listen())
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, database = stack.enter_context(service)
        owner = await stack.enter_async_context(login(url, cert.parent, initial))
        password = secrets.token_urlsafe(24)
        await rotate(owner, initial, password)
        peer = await stack.enter_async_context(login(url, cert.parent, password))
        base = "targets/" + success(await owner.post(ENROLL, json=host.enrollment(False)))["targetId"]
        prefs = success(await owner.get(base + "/preferences"))
        w = Workspace(
            host, owner, peer, None, base, dict(epoch=prefs["epoch"], scope=prefs["scope"]), database
        )
        if live:
            w.socket = await stack.enter_async_context(
                workbench(peer, url, cert.parent, peer.headers["X-RC-Device"])
            )
        await scenario(w)
        check(not host.responses and not host.unexpected, "unexpected native operation")
        check(
            not any(host.calls(m) for m in ("thread/start", "turn/start", "turn/steer", "turn/interrupt")),
            "native writes",
        )
        if not live:
            check(not host.calls("thread/resume"), "no history wakeup")
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "no journal operations")
    print("PASS", "Rust" if binary else "Python", mode, flush=True)


def main(description, host_type, cases, *, live_scenario=attachment):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--python-only", action="store_true")
    mode.add_argument("--candidate-only", action="store_true")
    parser.add_argument("--case", choices=cases, action="append")
    args = parser.parse_args()
    if not args.python_only and not args.binary:
        parser.error("binary required unless --python-only")
    binaries = [] if args.candidate_only else [None]
    if not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    for binary in binaries:
        for case in args.case or cases:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                scenario = cases[case]
                asyncio.run(
                    exercise(
                        Path(tmp),
                        binary,
                        args.dist.resolve(strict=True),
                        case,
                        host_type,
                        scenario,
                        live=scenario is live_scenario,
                    )
                )
    finish()


if __name__ == "__main__":
    main(__doc__, Continuation, CASES)
