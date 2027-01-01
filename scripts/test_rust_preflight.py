"""P3-02. Native removal, rename and batch preflight on private fixture data."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_delivery import reconnect
from test_rust_intent import conflict, hidden
from test_rust_p3_writes import Project


class Operations(Project):
    def __init__(self, root):
        super().__init__(root)
        self.names = {}
        self.related = ""
        self.gate = None
        self.reads = 0
        self.unknown = None
        self.side = str(uuid4())

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.names:
            row["name"] = self.names[thread]
        if thread == self.side:
            row.update(
                attachedToThreadId=self.threads[0],
                forkedFromId=self.threads[0],
                threadSource="tui_side_chat" if self.related != "foreign" else "other",
                name="side",
            )
        return row

    async def rpc(self, ws, method, params):
        if self.gate and method == "thread/read" and params["threadId"] == self.gate:
            self.reads += 1
        if self.gate and self.reads >= 2 and method == "account/read":
            self.gate = None
            self.pause = method
        if method == "thread/list" and self.related and not params["archived"]:
            if params.get("attachedToThreadId") == self.threads[0]:
                return {"data": [self.meta(self.side)]}
            if params.get("ancestorThreadId") == self.side and self.related == "nested":
                return {"data": [dict(self.meta(self.threads[4]), parentThreadId=self.side)]}
        if method == "thread/name/set":
            check(set(params) == {"threadId", "name"}, "invalid native rename params")
            self.names[params["threadId"]] = params["name"]
            return {}
        if method == "thread/delete":
            return {}
        if method == "thread/archive" and self.unknown == params["threadId"]:
            self.pause = method
        result = await super().rpc(ws, method, params)
        if method == "thread/list" and params.get("sortKey") == "recency_at" and not params["archived"]:
            for row in result["data"]:
                if row["id"] in self.names:
                    row.update(name=None, preview="first message")
        return result


async def titles(t):
    h = t.host
    path = t.thread(0) + "/rename"
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")
    for name in ("  ", "x" * 121):
        check((await t.client.post(path, json=t.body(name=name))).status_code == 422, "invalid title")
    data = t.body(name="  你好  ")
    result = success(await t.client.post(path, json=data))
    check(result["state"] == "confirmed", "rename")
    check(success(await t.client.post(path, json=dict(data, name="你好", archived=False))) == result, "retry")
    conflict(await t.client.post(path, json=dict(data, name="changed")))
    check(h.calls("thread/name/set") == [dict(threadId=h.threads[0], name="你好")], "rename parameters")

    async def title():
        rows = success(await t.client.get(t.base + "/threads"))["threads"]
        return next(row["title"] for row in rows if row["id"] == h.threads[0])

    check(await title() == "你好", "delayed catalog overwrote confirmed name")
    h.names[h.threads[0]] = "native title"
    check(await title() == "native title", "later native name lost")
    check(
        success(await t.client.post(t.thread(1) + "/archive", json=t.body()))["state"] == "confirmed",
        "archive",
    )
    check(not h.calls("turn/interrupt") and h.threads[1] not in h.saved, "forced interruption")
    archived = await t.client.post(t.thread(1) + "/rename", json=t.body(name="saved", archived=True))
    check(success(archived)["state"] == "confirmed" and h.names[h.threads[1]] == "saved", "archive title")
    check(len(h.calls("thread/name/set")) == 2, "rename repeated")


async def diagnostics(t):
    h = t.host
    url = t.thread(0) + "/delete-diagnostics"

    async def inspect():
        return success(await t.client.get(url, params=dict(epoch=t.epoch)))

    h.related = "valid"
    single = await inspect()
    check(single["activeReferenceCount"] == 0 and single["items"][0]["canInclude"], "side chat")
    for h.related in ("foreign", "nested"):
        data = await inspect()
        check(not any(row["canInclude"] for row in data["items"]), "unsafe side offered")
    h.related = "loaded"
    h.loaded.add(h.side)
    page = await inspect()
    check(page["activeReferenceCount"] == 1 and len(page["items"]) == 1, "duplicate side references")
    check(not page["items"][0]["canInclude"], "loaded side offered")
    h.loaded.remove(h.side)
    h.related = ""
    check((await inspect())["activeReferenceCount"] == 0, "references not released")
    check(not h.calls("thread/delete"), "diagnosis sent delete")


def error_reply(host, code, message):
    ws, raw = host.held[0]
    host.held[0] = ws, json.dumps({"id": json.loads(raw)["id"], "error": dict(code=code, message=message)})


async def removal(t, rust):
    h = t.host
    if rust:
        for action in ("archive", "delete"):
            h.gate, h.reads = h.threads[0], 0
            call = (
                t.client.post(t.thread(0) + "/archive", json=t.body())
                if action == "archive"
                else t.client.request("DELETE", t.thread(0), json=t.body(confirmId=h.threads[0]))
            )
            async with h.hold(None, [call]) as tasks:
                h.pause = None
                await h.emit("thread/started", thread=dict(h.meta(h.threads[4]), parentThreadId=h.threads[0]))
            check(success(tasks[0].result())["state"] == "rejected", "late event did not invalidate removal")
        check(len(h.calls("thread/archive")) == 1 and not h.calls("thread/delete"), "late dispatch")
    data = t.body(confirmId=h.threads[2])
    async with h.hold("thread/delete", [t.client.request("DELETE", t.thread(2), json=data)]) as tasks:
        error_reply(h, -32600, f"thread {h.threads[2]} already has an active writer")
    result = success(tasks[0].result())
    check(
        result["state"] == "rejected" and result["deleteBlock"]["reason"] == "occupied_elsewhere",
        ("known refusal", result["state"]),
    )
    check(len(h.calls("thread/delete")) == 1, "known rejection replayed")


async def batch(t, rust):
    h = t.host
    items = [dict(threadId=ident, operationId=str(uuid4())) for ident in h.threads[5:8]]
    body = dict(connectionEpoch=t.epoch, batchId=str(uuid4()), action="archive", confirmed=True, items=items)
    path = t.base + "/batch"
    url = t.base + "/batches/" + body["batchId"]
    h.unknown = h.threads[6]
    async with h.hold(None, [t.client.post(path, json=body)]) as tasks:
        error_reply(h, -32001, "unconfirmed")
    outcome = success(tasks[0].result())
    check([r["state"] for r in outcome["items"]] == ["confirmed", "unknown", "skipped"], "batch ambiguity")
    check(success(await t.client.post(path, json=body)) == outcome, "duplicate admission")
    check(success(await t.client.get(url)) == outcome, "batch lookup")
    with t.db:
        t.db.execute("UPDATE central_batch_members SET decision='pending' WHERE decision='skipped'")
    check(success(await t.client.get(url)) == outcome, "abandoned reservation not settled")
    if rust:
        # Exchange whole ordered members. Both joined operation rows still match.
        def swap():
            with t.db:
                for old, new in ((0, 10), (1, 0), (10, 1)):
                    t.db.execute("UPDATE central_batch_members SET position=? WHERE position=?", (new, old))

        swap()
        hidden(await t.client.get(url))
        hidden(await t.client.post(path, json=body))
        swap()
        check(success(await t.client.get(url)) == outcome, "restored manifest")
    with t.db:
        t.db.execute("DELETE FROM central_operations WHERE operation_id=?", (items[1]["operationId"],))
    hidden(await t.client.get(url))
    check(
        [p["threadId"] for p in h.calls("thread/archive")] == [h.threads[i] for i in (1, 5, 6)],
        "archive resent or skipped sibling dispatched",
    )


async def lost_connection(t):
    h = t.host
    items = [dict(threadId=ident, operationId=str(uuid4())) for ident in h.threads[8:10]]
    body = dict(connectionEpoch=t.epoch, batchId=str(uuid4()), action="archive", confirmed=True, items=items)
    h.unknown = h.threads[8]
    attempts = len(h.calls("thread/archive"))
    async with h.hold(None, [t.client.post(t.base + "/batch", json=body)]) as tasks:
        wire, _ = h.held.pop()
        await wire.close()
    response = tasks[0].result()
    check(response.status_code in (404, 409, 503), ("lost connection", response.status_code))
    await reconnect(t, h.account)
    path = t.base + "/batches/" + body["batchId"]
    result = success(await t.client.get(path))
    check([row["state"] for row in result["items"]] == ["unknown", "skipped"], "lost in-flight member")
    check(success(await t.client.post(t.base + "/batch", json=body)) == result, "lost batch resubmitted")
    check(len(h.calls("thread/archive")) == attempts + 1, "unadmitted sibling dispatched")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Operations(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                t = Target(actor, host, db, link)
                await titles(t)
                await diagnostics(t)
                await removal(t, binary is not None)
                await batch(t, binary is not None)
                await lost_connection(t)
                check(not host.unexpected, host.unexpected)
    print("PASS", "Rust" if binary else "Python", "rename, side chat, occupancy, batch settlement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
