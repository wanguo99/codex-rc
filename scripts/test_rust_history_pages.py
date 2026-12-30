"""P2-04 F16. Mainline history reads and reading position writes on an isolated SSH peer."""

import argparse
import asyncio
from contextlib import AsyncExitStack
import json
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from websockets.exceptions import ConnectionClosed

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success, workbench
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_manual_stop import settled
from test_rust_reading_position import EMPTY, MARK, ReadingHost, Workspace, refused
from test_rust_roles import create


ITEMS = "thread/items/list"
TURNS = "thread/turns/list"
ATTACH = ("inline", "missing", "idle")
FIRST = dict(limit=1, itemsView="notLoaded", sortDirection="desc")


def turn(name):
    return dict(id=name, status="completed", itemsView="notLoaded", items=[])


def item(name, kind="agentMessage", **fields):
    return {"id": name, "type": kind, **fields}


def page(turn_id, items, more=None):
    return {"data": [{"turnId": turn_id, "item": it} for it in items], "nextCursor": more}


class History(ReadingHost):
    def __init__(self, root, mode):
        super().__init__(root)
        self.mode = mode
        self.child = []
        self.materialized = False
        if mode in ATTACH:
            self.loaded.add(ACTIVE)

    async def handle(self, ws):
        self.clients.add(ws)
        child = False
        try:
            async for raw in ws:
                frame = json.loads(raw)
                self.frames.append(frame)
                method = frame.get("method")
                if not method:
                    self.responses.append(frame)
                    continue
                if "id" not in frame:
                    continue
                args = frame.get("params", {})
                if method == "initialize":
                    child = args["capabilities"] == {"experimentalApi": True}
                if child:
                    self.child.append(method)
                result = await self.rpc(ws, method, args)
                answer = {"result": result}
                if method == TURNS and self.mode == "blank" and not self.materialized:
                    ident = args["threadId"]
                    answer = {
                        "error": {
                            "code": -32600,
                            "message": f"thread {ident} is not materialized yet; thread/turns/list is unavailable before first user message",
                        }
                    }
                await ws.send(json.dumps({"id": frame["id"], **answer}))
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)

    def activity_batch(self, params):
        ident = params["turnId"]
        cursor = params.get("cursor")
        start = int(cursor or 0)
        attempt = sum(p["turnId"] == ident and p.get("cursor") == cursor for p in self.calls(ITEMS))

        def tool(number):
            return item(f"{ident}-{number}", "commandExecution", command="pwd", status="completed")

        if ident != "normal" and attempt == 1:
            if start == 0:
                return page("wrong-turn", [tool(60)])
            if start == 30:
                return page(ident, [tool(30)], cursor)
        if start == 60 and (ident == "normal" or attempt == 2):
            return page(ident, [tool(0)])

        # The current turn overlaps by one item. The cycle page has entirely new IDs.
        head = 59 if ident == "current" else 60
        numbers = [*range(head, head - 30, -1), *range(30, 0, -1), *range(90, 60, -1)]
        end = min(start + params["limit"], len(numbers))
        more = "30" if end == len(numbers) else str(end)
        return page(ident, [tool(n) for n in numbers[start:end]], more)

    async def rpc(self, ws, method, params):
        if method == "thread/resume" and self.mode in ATTACH:
            latest = turn("latest")
            if self.mode == "inline":
                latest["items"] = [item("embedded", text="inline", completedAtMs=2000)]
                latest["itemsView"] = "full"
            result = {"thread": self.meta(ACTIVE)}
            if self.mode != "missing":
                result["initialTurnsPage"] = {"data": [latest]}
            return result
        if method == "thread/start" and self.mode == "blank":
            # Native discovery can publish the idle row before turn history exists.
            ident = str(uuid4())
            self.saved.add(ident)
            self.loaded.add(ident)
            return {"thread": self.meta(ident)}
        if method == "turn/start" and self.mode == "blank":
            self.materialized = True
        if method == TURNS:
            if self.mode == "long_position":
                if params.get("cursor"):
                    check(params["cursor"] == "c" * 3900, "turn position truncated")
                    return {"data": [turn("older")]}
                return {"data": [turn("latest")], "nextCursor": "c" * 3900}
            number = int(params.get("cursor") or 0)
            current = turn("latest" if not number else f"previous-{number}")
            more = str(number + 1) if self.mode in ("cursor", "pages") and number < 3 else None
            if self.mode == "malformed":
                return {"data": [current, turn("second")]}
            return {"data": [current], "nextCursor": more}
        if method == ITEMS:
            if self.mode == "activity_cycle":
                return self.activity_batch(params)
            cursor = params.get("cursor")
            ident = params.get("turnId", "latest")
            reply = item("reply", text="reply-" + ident)
            if self.mode == "activity":
                tool = item(
                    "tool",
                    "commandExecution",
                    command="pwd",
                    aggregatedOutput="synthetic",
                    status="completed",
                )
                return page(ident, [reply, tool])
            if self.mode == "budget":
                if not cursor:
                    return page(ident, [item("hidden", "unknown")], "large")
                if cursor == "large":
                    return page(
                        ident, [reply, item("large", "unknown", payload="x" * (2 * 1024 * 1024))], "last"
                    )
                return page(ident, [item("end", text="continued")])
            if self.mode == "sparse":
                return page(ident, [item("skip", "unknown")], str(int(cursor or 0) + 1))
            if self.mode == "times":
                if not cursor:
                    return page(ident, [item("tool", "commandExecution", completedAtMs=99000)], "second")
                if params["threadId"] == SAVED:
                    return page(ident, [reply, item("prior", text="earlier", completedAtMs=51000)])
                return page(
                    ident,
                    [
                        item("new", text="agent", completedAtMs=53000),
                        item(
                            "prompt",
                            "userMessage",
                            content=[{"type": "text", "text": "prompt"}],
                            startedAtMs=41000,
                        ),
                    ],
                )
            if self.mode == "search":
                if cursor:
                    return page(ident, [item("prior", text="a second sample")])
                return page(
                    ident,
                    [item("hit", text="example sample"), item("partial", text="z" * 100001 + "sample")],
                    "more",
                )
            return page(ident, [reply])
        return await super().rpc(ws, method, params)


async def transcript(w, cursor=None):
    return success(await w.owner.get(w.thread() + "/transcript", params={"cursor": cursor} if cursor else {}))


async def cursor(w):
    path = w.thread() + "/transcript"
    first = await transcript(w)
    params = {"cursor": first["nextCursor"]}
    check(bool(params["cursor"]), "history continuation")
    refused(await w.other.get(path, params=params), 404)
    refused(await w.owner.get(w.thread(SAVED) + "/transcript", params=params), 409)
    refused(await w.owner.get(w.extra + "/threads/" + ACTIVE + "/transcript", params=params), 409)
    same = success(await w.owner.get(path, params=params))
    peer = success(await w.peer.get(path, params=params))
    # Each response may mint a fresh opaque continuation for the same position.
    check(bool(peer.pop("nextCursor")) and bool(same.pop("nextCursor")), "one older turn remains")
    check(peer == same, "same owner on separate device")
    await stopped(w.owner, w.base, w.query["epoch"])
    success(await w.owner.post(w.base + "/connect", json=w.host.enrollment(False)["credential"]))
    await settled(w.owner, w.base, "online")
    refused(await w.owner.get(path, params=params), 409)


async def long_position(w):
    first = await transcript(w)
    token = first["nextCursor"]
    check(token and len(token) <= 4200, "long transcript token exceeded HTTP bounds")
    path = w.thread() + "/transcript"
    refused(await w.peer.get(w.thread(SAVED) + "/transcript", params={"cursor": token}), 409)
    next_page = success(await w.peer.get(path, params={"cursor": token}))
    check(not next_page["nextCursor"] and next_page["turns"][0]["id"] == "older", "long transcript position")


async def pages(w):
    position = None
    for expected in (["latest"], ["previous-2", "previous-1"], ["previous-3"]):
        result = await transcript(w, position)
        check([t["id"] for t in result["turns"]] == expected, "one recent, then up to two older")
        check(
            [t["items"][0]["text"] for t in result["turns"]] == ["reply-" + t for t in expected],
            "page bodies",
        )
        check(bool(result.get("prefetchOlder")) == (position is None), "first page prefetch")
        position = result.get("nextCursor")
    check(
        not position and len(w.host.calls(TURNS)) == len(w.host.calls(ITEMS)) == 4, "complete page traversal"
    )
    check(
        all(p["limit"] == 1 and p["itemsView"] == "notLoaded" for p in w.host.calls(TURNS)), "metadata only"
    )


async def malformed(w):
    refused(await w.owner.get(w.thread() + "/transcript"), 409)
    check(not w.host.calls(ITEMS), "bad metadata must not lead to item reads")


async def attach(w):
    async with asyncio.timeout(8):
        while not w.host.calls("thread/resume"):
            await asyncio.sleep(0.05)
        while not success(await w.owner.get(w.thread() + "/control"))["thread"]["attached"]:
            await asyncio.sleep(0.05)
    check(
        w.host.calls("thread/resume") == [dict(threadId=ACTIVE, excludeTurns=True, initialTurnsPage=FIRST)],
        "one lightweight attachment",
    )
    check(len(w.host.calls(TURNS)) == int(w.host.mode == "missing"), "metadata fallback")
    count = int(w.host.mode != "inline")
    check(
        len(w.host.calls(ITEMS)) == w.host.child.count(ITEMS) == count,
        "read-only channel fills missing bodies only",
    )


async def blank(w):
    def op(**kwargs):
        return dict(operationId=str(uuid4()), connectionEpoch=w.query["epoch"], **kwargs)

    paths = success(await w.owner.get(w.base + "/directories"))["paths"]
    check("/workspace" in paths, "authorized synthetic directory")
    receipt = success(await w.owner.post(w.base + "/threads", json=op(cwd="/workspace")))
    check(receipt["state"] == "confirmed", "new blank fixture")
    thread = w.thread(receipt["threadId"])
    before = success(await w.owner.get(thread + "/transcript"))
    check(not before["turns"] and not before.get("nextCursor"), "confirmed blank")
    ordinary = await w.owner.get(w.thread(SAVED) + "/transcript")
    check(ordinary.is_error and "turns" not in ordinary.json(), "same RPC error on cold history rejected")
    sent = success(await w.owner.post(thread + "/messages", json=op(text="synthetic", expectedTurnId=None)))
    check(sent["state"] == "confirmed", "first message")
    after = success(await w.owner.get(thread + "/transcript"))
    check(after["turns"][0]["items"][0]["text"] == "reply-latest", "materialized history")
    check(
        len(w.host.calls("turn/start")) == len(w.host.calls("thread/start")) == 1,
        "explicit fixture writes only",
    )


async def budget(w):
    first = await transcript(w)
    check([p["limit"] for p in w.host.calls(ITEMS)] == [4, 16], "adaptive batch and byte stop")
    check(
        first["turns"][0]["items"][0]["id"] == "reply" and first.get("nextCursor"), "whole large native page"
    )
    last = await transcript(w, first["nextCursor"])
    check(
        last["turns"][0]["items"][0]["id"] == "end" and not last.get("nextCursor"), "same turn continuation"
    )


async def sparse(w):
    first = await transcript(w)
    check(first.get("nextCursor") and len(w.host.calls(ITEMS)) == 24, "sparse transcript bounded")
    activity = success(await w.peer.get(w.thread() + "/turns/latest/activity"))
    check(activity.get("nextCursor") and len(w.host.calls(ITEMS)) == 36, "sparse activity bounded")


async def activity(w):
    row = (await transcript(w))["turns"][0]
    check(row.get("hasActivity") and [i["id"] for i in row["items"]] == ["reply"], "tools kept out of chat")
    expanded = success(await w.owner.get(w.thread() + "/turns/latest/activity"))
    check([i["id"] for i in expanded["items"]] == ["tool"], "activity contains only tool")
    chat, tool = w.host.calls(ITEMS)
    check(
        chat.get("deferOutput", {}).get("commandExecution") and not tool.get("deferOutput"),
        "explicit output only",
    )


async def activity_cycle(w):
    """INT-025. H109 rejects a stall but exposes the repeated successor across HTTP pages."""

    async def read(ident, cursor, positions, numbers=None, *, actor=w.owner):
        before = len(w.host.calls(ITEMS))
        path = w.thread() + f"/turns/{ident}/activity"
        reply = await actor.get(path, params={"cursor": cursor} if cursor is not None else {})
        calls = w.host.calls(ITEMS)[before:]
        check(
            all(p["threadId"] == ACTIVE and p["turnId"] == ident for p in calls),
            (ident, "native activity scope"),
        )
        actual = [p.get("cursor") for p in calls]
        check(actual == positions, (ident, "native activity positions", positions, actual))
        if numbers is None:
            refused(reply, 409)
            check(not {"items", "nextCursor"} & reply.json().keys(), "no rejected activity page")
            return
        check(reply.status_code == 200, (ident, "activity HTTP status", reply.status_code))
        data = success(reply)
        check([row["id"] for row in data["items"]] == [f"{ident}-{n}" for n in numbers], (ident, "rows"))
        return data["nextCursor"]

    # Small records fill 30 slots in native batches of 4, 16 and 10.
    first, second, third = [None, "4", "20"], ["30", "34", "50"], ["60", "64", "80"]
    normal = await read("normal", None, first, range(31, 61))
    check(normal, "normal activity continuation")
    suffix = "/turns/normal/activity"
    params = {"cursor": normal}
    before = len(w.host.calls(ITEMS))
    refused(await w.other.get(w.thread() + suffix, params=params), 404)
    refused(await w.owner.get(w.thread(SAVED) + suffix, params=params), 409)
    refused(await w.owner.get(w.extra + "/threads/" + ACTIVE + suffix, params=params), 409)
    refused(await w.owner.get(w.thread() + suffix, params=params | {"archived": "true"}), 409)
    check(len(w.host.calls(ITEMS)) == before, "activity scope must be checked before reading")
    for ident in ("middle", "latest", "current"):
        await read(ident, normal, [])  # A different turn must fail before reading native items.
        await read(ident, None, [None])  # Wrong turn in the first native response.
        a = await read(ident, None, first, range(30, 60) if ident == "current" else range(31, 61))
        check(a and a != normal, (ident, "scoped first successor"))
        await read(ident, a, ["30"])  # Immediate stall, then manual retry at A.
        b = await read(ident, a, second, range(1, 31))
        check(b and b != a, (ident, "advancing successor"))
        repeated = await read(ident, b, third, range(61, 91))
        check(repeated == a, (ident, "A -> B -> A must preserve the public successor"))
        # A client rejecting the cycle keeps B for its explicit retry.
        last = await read(ident, b, ["60"], [0])
        check(last is None, (ident, "retry reached the end"))

    # The independent turn can still finish normally at the same native offsets.
    older = await read("normal", normal, second, range(1, 31), actor=w.peer)
    check(older and older != normal, "normal second successor")
    check(await read("normal", older, ["60"], [0]) is None, "normal activity end")
    check(not w.host.calls(TURNS) and not w.host.calls("thread/items/read"), "activity list reads only")
    await stopped(w.owner, w.base, w.query["epoch"])
    success(await w.owner.post(w.base + "/connect", json=w.host.enrollment(False)["credential"]))
    await settled(w.owner, w.base, "online")
    await read("normal", normal, [])  # The new connection must not resolve the old position.


async def times(w):
    for thread, expected in ((ACTIVE, (53, 41)), (SAVED, (None, None))):
        data = success(await w.owner.get(w.thread(thread) + "/message-time"))
        check((data["lastMessageAt"], data["lastInputAt"]) == expected, "latest message and input clocks")
    check(len(w.host.calls(ITEMS)) == 4 and not w.host.calls(TURNS), "item clocks only")


async def search(w):
    path = w.thread() + "/history-search"

    async def find(query, **extra):
        reply = await w.owner.post(path, json=dict(query=query, **extra))
        check("x-rc-stub" not in reply.headers, "search implementation")
        return reply

    first = success(await find("SAMPLE"))
    check(
        first["scanned"] == 2 and first["partialCount"] == 1 and not first["limitReached"], "partial search"
    )
    check([v["itemId"] for v in first["matches"]] == ["hit"], "first excerpt")
    continuation = first["nextCursor"]
    check(continuation, "search cursor")
    refused(await find("new", cursor=continuation), 409)
    refused(await find("SAMPLE", keywords=True, cursor=continuation), 409)
    last = success(await find("SAMPLE", cursor=continuation))
    check(last["matches"][0]["itemId"] == "prior" and not last["nextCursor"], "continuation")
    check(not success(await find("sample example"))["matches"], "literal mode")
    check(success(await find("sample example", keywords=True))["matches"], "keywords")


async def revision(w):
    results = await asyncio.gather(w.write(0, MARK), w.write(0, MARK | {"offset": 20}, actor=w.peer))
    check(sorted(r.status_code for r in results) == [200, 409], "one winner")
    (saved,) = [success(r) for r in results if r.status_code == 200]
    check(saved["revision"] == 1 and saved == success(await w.read()), "peer revision")
    refused(next(r for r in results if r.status_code == 409), 409, "READING_POSITION_CHANGED")
    cleared = success(await w.write(1, None))
    check(
        cleared == {"revision": 2, "mark": None} and success(await w.write(2, None)) == cleared,
        "repeated clearing",
    )


async def validation(w):
    for name, value in (
        ("pages", 0),
        ("block", -2),
        ("width", -1),
        ("fraction", 1.1),
        ("fraction", -0.1),
        ("item", "长" * 513),
        ("turn", "x" * 513),
        ("offset", "Infinity"),
        ("extra", "unused"),
    ):
        refused(await w.write(0, MARK | {name: value}), 422)
    check(success(await w.read()) == EMPTY, "bad marks not persisted")
    mark = MARK | dict(item="字" * 512, turn="字" * 512, fraction=1, block=-1, width=0)
    check(success(await w.write(0, mark)) == dict(revision=1, mark=mark), "character bounds")


CASES = {
    f.__name__: f
    for f in (
        cursor,
        long_position,
        pages,
        malformed,
        blank,
        budget,
        sparse,
        activity,
        activity_cycle,
        times,
        search,
        revision,
        validation,
    )
}
CASES.update(dict.fromkeys(ATTACH, attach))


async def run(root, binary, dist, case):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        host = History(root / "first", case)
        await stack.enter_async_context(host.listen())
        hosts = [host]
        if case in ("cursor", "activity_cycle"):
            hosts.append(await stack.enter_async_context(History(root / "second", case).listen()))
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, database = stack.enter_context(service)
        owner = await stack.enter_async_context(login(url, cert.parent, initial))
        pw = secrets.token_urlsafe(24)
        await rotate(owner, initial, pw)
        peer = await stack.enter_async_context(login(url, cert.parent, pw))
        other = None
        if case in ("cursor", "activity_cycle"):
            _, secret = await create(owner, url, cert.parent, "viewer")
            other = await stack.enter_async_context(login(url, cert.parent, secret, "viewer"))
        bases = []
        for h in hosts:
            target = success(await owner.post(ENROLL, json=h.enrollment(False) | {"label": h.root.name}))
            bases.append("targets/" + target["targetId"])
        prefs = success(await owner.get(bases[0] + "/preferences"))
        w = Workspace(
            host, owner, peer, other, bases[0], dict(epoch=prefs["epoch"], scope=prefs["scope"]), database
        )
        if len(bases) > 1:
            w.extra = bases[1]
        if case in ATTACH:
            await stack.enter_async_context(workbench(peer, url, cert.parent, peer.headers["X-RC-Device"]))
        await CASES[case](w)
        for h in hosts:
            check(
                not h.responses and not h.unexpected,
                ("unexpected native effects", h.unexpected, len(h.responses)),
            )
            check(not h.calls("turn/steer"), "no steering")
            if case not in ATTACH:
                check(not h.calls("thread/resume"), "no history attachment")
            if case != "blank":
                check(not h.calls("turn/start") and not h.calls("thread/start"), "no writes")
    print("PASS", "Rust" if binary else "Python", case, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--python-only", action="store_true")
    mode.add_argument("--candidate-only", action="store_true")
    parser.add_argument("--case", choices=CASES, action="append")
    args = parser.parse_args()
    if not args.python_only and not args.binary:
        parser.error("binary required unless --python-only")
    binaries = [] if args.candidate_only else [None]
    if not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    for binary in binaries:
        for case in args.case or CASES:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), case))
    finish()
