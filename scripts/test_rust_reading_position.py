"""F16-001/036. Real v2 reads, isolated private stores and a synthetic SSH history."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from dataclasses import dataclass
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success, workbench
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_manual_stop import settled
from test_rust_roles import create
from test_rust_shared_reads import Host, blocked

EMPTY = dict(revision=0, mark=None)
MARK = dict(turn=ACTIVE, item="reply", width=420, offset=-250, pages=1, block=3, fraction=0.3)
FIRST = dict(revision=1, mark=MARK)
SETTINGS = dict(
    theme="system",
    chatWidth=90,
    statusFields=["model"],
    renderAllMessages=False,
    autoInteractionPopup=True,
    terminalPasteEnter=True,
    confirmSystemPaste=True,
)


class ReadingHost(Host):
    def __init__(self, root):
        super().__init__(root)
        self.archive = set()
        self.history_omissions = set()
        self.temporary = str(uuid4())

    def meta(self, thread):
        data = super().meta(thread)
        if thread == self.temporary:
            data["ephemeral"] = True
        return data

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            check(params["currentAccountOnly"], "native account filter")
            if params.get("archived"):
                return {"data": [self.meta(t) for t in params["includedThreadIds"] if t in self.archive]}
            if params.get("useStateDbOnly") and self.history_omissions:
                result = await super().rpc(ws, method, params)
                return dict(result, data=[r for r in result["data"] if r["id"] not in self.history_omissions])
        return await super().rpc(ws, method, params)


def refused(reply, status, code=None):
    check(reply.status_code == status, ("expected/actual", status, reply.status_code))
    data = reply.json()
    check("x-rc-stub" not in reply.headers and not {"turns", "mark", "revision"} & data.keys(), "denied")
    if code:
        check(data.get("code") == code, ("expected/actual", code, data.get("code")))


@dataclass
class Workspace:
    host: ReadingHost
    owner: object
    peer: object
    other: object
    base: str
    query: dict
    database: Path

    def thread(self, thread=ACTIVE):
        return f"{self.base}/threads/{thread}"

    async def read(self, thread=ACTIVE, *, actor=None, **params):
        return await (actor or self.peer).get(self.thread(thread) + "/reading", params=self.query | params)

    async def write(self, revision, mark, *, actor=None, **params):
        return await (actor or self.owner).patch(
            self.thread() + "/reading", params=self.query | params, json=dict(revision=revision, mark=mark)
        )

    async def start(self):
        check(success(await self.read()) == EMPTY, "no initial bookmark")
        check(success(await self.write(0, MARK)) == FIRST, "save synthetic mark")
        check(success(await self.read()) == FIRST, "peer bookmark")


async def history(w):
    h = w.host
    h.saved.add(h.temporary)
    for thread in (SAVED, ACTIVE):
        path = w.thread(thread) + "/transcript"
        refused(await w.other.get(path), 404)
        view = success(await w.peer.get(path))
        check(view["targetId"] == w.base.split("/")[-1] and view["epoch"] == w.query["epoch"], "scope")
        check(view["threadId"] == thread, "thread")
        check(view["turns"][0]["items"][0]["text"] == h.private + thread, "right body")
    before = len(h.calls("thread/turns/list"))
    for thread in (h.temporary, str(uuid4())):
        refused(await w.owner.get(w.thread(thread) + "/transcript"), 404)
    check(len(h.calls("thread/turns/list")) == before, "no history read after denial")
    check(any(c.get("includedThreadIds") == [SAVED] for c in h.calls("thread/list")), "history membership")
    check(not h.loaded, "unloaded histories stayed asleep")


async def online(w):
    # Wait for the normal background subscription. Temporarily omitting an
    # attached, verified thread from history must not cause a second attachment.
    async with asyncio.timeout(8):
        while not w.host.calls("thread/resume"):
            await asyncio.sleep(0.05)
        while not success(await w.owner.get(w.thread() + "/control"))["thread"]["attached"]:
            await asyncio.sleep(0.05)
    # Only the saved-history query omits this row. Discovery is allowed
    # to verify the live account at any point during the two reads.
    w.host.history_omissions.add(ACTIVE)
    before = len(w.host.calls("thread/list"))
    view = success(await w.owner.get(w.thread() + "/transcript"))
    check(view["threadId"] == ACTIVE and view["epoch"] == w.query["epoch"], "verified live scope")
    check(success(await w.read()) == EMPTY, "live reading scope")
    check(
        not any(p.get("useStateDbOnly") for p in w.host.calls("thread/list")[before:]),
        "live read queried history",
    )
    # Actual account removal is a separate transition. Keep the original
    # omission and require both APIs to deny reads after an explicit scan.
    w.host.saved.remove(ACTIVE)
    check(success(await w.owner.post(w.base + "/scan"))["total"] == 0, "removed root still attached")
    refused(await w.owner.get(w.thread() + "/transcript"), 404)
    refused(await w.read(), 404)


async def ordinary(w):
    await w.start()
    check(success(await w.read(SAVED)) == EMPTY, "thread isolation")
    refused(await w.read(str(uuid4())), 404)
    refused(await w.read(actor=w.other), 404)
    refused(await w.read(epoch=str(uuid4())), 409, "STALE_SCOPE")
    refused(await w.read(scope=secrets.token_hex(32)), 409, "STALE_SCOPE")
    check(success(await w.read()) == FIRST, "bad reads left position intact")
    check(not w.host.calls("thread/turns/list") and not w.host.calls("thread/items/list"), "metadata only")


async def account(w):
    await w.start()
    first = w.query.copy()
    for name in ("second", "synthetic"):
        await stopped(w.owner, w.base, w.query["epoch"])
        w.host.account = name
        status = success(await w.owner.post(w.base + "/connect", json=w.host.enrollment(False)["credential"]))
        if status["state"] == "connecting":
            status = await settled(w.owner, w.base, "online")
        check(status["state"] == "online", "manual account switch")
        prefs = success(await w.owner.get(w.base + "/preferences"))
        w.query = dict(scope=prefs["scope"], epoch=prefs["epoch"])
        check(w.query["epoch"] != first["epoch"], "new epoch")
        refused(await w.read(**first), 409, "STALE_SCOPE")
        if name == "second":
            check(w.query["scope"] != first["scope"], "new account")
            refused(await w.read(scope=first["scope"]), 409, "STALE_SCOPE")
            check(success(await w.read()) == EMPTY, "new account cannot see earlier mark")
        else:
            check(w.query["scope"] == first["scope"] and success(await w.read()) == FIRST, "original account")


async def disabled(w):
    await w.start()
    for revision, enabled in enumerate((False, True)):
        settings = SETTINGS | dict(
            syncReading=enabled, chatSwipeLeft="menu", chatButtons=[], planStageOrder="forward"
        )
        saved = success(await w.owner.put("appearance", json=dict(revision=revision, settings=settings)))
        check(saved["revision"] == revision + 1, "settings CAS")
        if not enabled:
            refused(await w.read(), 409, "READING_SYNC_DISABLED")
            refused(await w.write(1, None, actor=w.peer), 409, "READING_SYNC_DISABLED")
            refused(await w.write(1, MARK | {"offset": 10}, actor=w.peer), 409, "READING_SYNC_DISABLED")
    check(success(await w.read()) == FIRST, "opt-out preserved previous mark")
    advanced = dict(revision=2, mark=MARK | {"offset": 26, "fraction": 0.6})
    check(success(await w.write(1, advanced["mark"], actor=w.peer)) == advanced, "new scroll")
    check(success(await w.read(actor=w.owner)) == advanced, "reenabled across devices")


async def archived(w):
    await w.start()
    w.host.saved.remove(ACTIVE)
    w.host.archive.add(ACTIVE)
    check(success(await w.read(archived=True)) == EMPTY, "archive has its own namespace")
    second = dict(revision=1, mark=MARK | {"offset": 10})
    check(success(await w.write(0, second["mark"], archived=True)) == second, "archive mark")
    check(success(await w.read(archived=True)) == second, "archive peer")
    refused(await w.read(), 404)
    w.host.archive.clear()
    w.host.saved.add(ACTIVE)
    check(success(await w.read()) == FIRST, "archive cannot overwrite active mark")


async def deleted(w):
    # A completed marker plus a deliberately stale catalog entry: no native
    # deletion or cleanup command, and no creation of missing candidate tables.
    await w.start()
    target = w.base.split("/")[-1]
    personal = w.database.with_name(w.database.name + ".personal.sqlite3")
    with closing(sqlite3.connect(w.database.as_uri() + "?mode=ro", uri=True)) as db:
        workspace, user = db.execute(
            "SELECT workspace_id,user_id FROM target_grants WHERE target_id=? AND role='owner'", (target,)
        ).fetchone()
    with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db:
        check(
            db.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='thread_deletions'"
            ).fetchone(),
            "missing personal.thread_deletions",
        )
        with db:
            db.execute(
                "INSERT INTO thread_deletions(target,scope,thread,workspace,user,epoch,pending) VALUES(?,?,?,?,?,?,0)",
                (target, w.query["scope"], ACTIVE, workspace, user, w.query["epoch"]),
            )
    refused(await w.read(), 409, "STALE_SCOPE")
    refused(await w.write(1, None), 409, "STALE_SCOPE")


async def native(w):
    for kind in ("reading", "transcript"):
        start = len(w.host.calls("thread/list"))
        params = w.query if kind == "reading" else {}
        success(await w.peer.get(w.thread() + "/" + kind, params=params))
        calls = [p for p in w.host.calls("thread/list")[start:] if p.get("includedThreadIds") == [ACTIVE]]
        check(
            calls and all(p.get("useStateDbOnly") is True and not p["archived"] for p in calls),
            kind + " scoped state database lookup",
        )
        if kind == "reading":
            check(all(p["limit"] == 1 for p in calls), "single bookmark lookup")


async def retracted(w):
    await removed(w, transcript=True)


async def independent(w):
    await w.start()
    async with blocked(w.host, "membership", 1) as read:
        current = read(w.peer, w.thread() + "/reading", w.query)
        await w.host.wait(1)
        ws, _ = w.host.held[0]
        await ws.send(json.dumps({"method": "thread/archived", "params": {"threadId": "elsewhere"}}))
        await w.host.release()
        check(success(await current) == FIRST, "unrelated removal invalidated this bookmark")


async def removed(w, *, transcript=False):
    if not transcript:
        await w.start()
    async with blocked(w.host, "membership", 1) as read:
        future = (
            read(w.peer, w.thread() + "/transcript")
            if transcript
            else read(w.peer, w.thread() + "/reading", w.query)
        )
        await w.host.wait(1)
        ws, _ = w.host.held[0]
        # SSH delivers the archive notice before the earlier list response.
        await ws.send(json.dumps({"method": "thread/archived", "params": {"threadId": ACTIVE}}))
        await w.host.release()
        refused(await future, 409, None if transcript else "STALE_SCOPE")


CASES = {
    f.__name__: f
    for f in (
        history,
        ordinary,
        account,
        online,
        disabled,
        removed,
        retracted,
        independent,
        native,
        archived,
        deleted,
    )
}


async def run(root, binary, dist, case):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        host = ReadingHost(root)
        if case == "online":
            host.loaded.add(ACTIVE)
        await stack.enter_async_context(host.listen())
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, database = stack.enter_context(service)
        owner = await stack.enter_async_context(login(url, cert.parent, initial))
        pw = secrets.token_urlsafe(24)
        await rotate(owner, initial, pw)
        peer = await stack.enter_async_context(login(url, cert.parent, pw))
        check(owner.headers["X-RC-Device"] != peer.headers["X-RC-Device"], "distinct devices")
        other = None
        if case in {"history", "ordinary"}:
            _, secret = await create(owner, url, cert.parent, "viewer")
            other = await stack.enter_async_context(login(url, cert.parent, secret, "viewer"))
        target = success(await owner.post(ENROLL, json=host.enrollment(False)))
        base = "targets/" + target["targetId"]
        prefs = success(await owner.get(base + "/preferences"))
        query = dict(epoch=prefs["epoch"], scope=prefs["scope"])
        check(query["epoch"] == target["connectionEpoch"] and query["scope"], "account scope")
        if case == "online":
            await stack.enter_async_context(workbench(peer, url, cert.parent, peer.headers["X-RC-Device"]))
        await CASES[case](Workspace(host, owner, peer, other, base, query, database))
        check(not host.responses and not host.unexpected, "unexpected native effect")
        check(not any(host.calls(m) for m in ("turn/start", "turn/steer", "thread/start")), "no commands")
        attached = [p["threadId"] for p in host.calls("thread/resume")]
        check(attached == ([ACTIVE] if case == "online" else []), "history never resumed")
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "no journaled writes")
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
    # Archive storage is also available as an independent check.
    default = [case for case in CASES if case != "archived"]
    for binary in binaries:
        for case in args.case or default:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), case))
    finish()
