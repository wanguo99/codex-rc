"""P1-03. Synthetic SSH only. Check secondary-channel isolation and identity lifetimes."""

import argparse
import asyncio
from contextlib import closing
import json
import logging
from pathlib import Path
import secrets
import sqlite3
import tempfile
from unittest.mock import patch
from uuid import uuid4

import asyncssh
from websockets.asyncio.server import unix_serve
from websockets.exceptions import ConnectionClosed

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_connection_capacity import authorize
from test_rust_shared_reads import Host, cancel


ITEMS = "thread/items/list"
READY = {"method": "account/updated", "params": {"authMode": "chatgpt", "reason": "workspaceRoutingReady"}}


async def until(predicate):
    async with asyncio.timeout(4):
        while not predicate():
            await asyncio.sleep(0.015)


class History(Host):
    mode = None
    primary = None

    def __init__(self, root):
        super().__init__(root)
        self.routes = {}
        self.child_pages = []
        self.opened = asyncio.Event()
        self.release_open = asyncio.Event()

    async def handle(self, ws):
        self.clients.add(ws)
        methods = self.routes[ws] = []
        try:
            async for raw in ws:
                frame = json.loads(raw)
                self.frames.append(frame)
                method = frame.get("method")
                methods.append(method)
                params = frame.get("params", {})
                if method == "initialize":
                    if not self.primary:
                        self.primary = ws
                        check(
                            params["capabilities"]
                            == {"experimentalApi": True, "requiredHumanApproval": True},
                            "primary caps",
                        )
                    else:
                        self.history.add(ws)
                        check(params["capabilities"] == {"experimentalApi": True}, "history caps")
                if not method:
                    self.unexpected.append("response")
                    continue
                if "id" not in frame:
                    continue
                reply = {"id": frame["id"]}
                if ws in self.history and method == "account/read" and self.mode == "managed":
                    reply["result"] = {"account": {"type": "chatgpt"}}
                elif ws in self.history and method == "accountSession/list":
                    check(params == {"refreshWorkspaceMetadata": False}, "account refresh")
                    reply["result"] = {
                        "activeSessionId": "one",
                        "sessions": [
                            {
                                "sessionId": "one",
                                "isActive": True,
                                "userId": self.account,
                                "selectedWorkspaceAccountId": "team",
                            }
                        ],
                    }
                else:
                    reply["result"] = await self.rpc(ws, method, params)
                if method == ITEMS:
                    check(ws in self.history, "item reached live channel")
                    self.child_pages.append((ws, params))
                    if self.mode == "large" or self.mode == "reduce" and params["limit"] > 1:
                        await ws.close(code=1009)
                        return
                    if self.mode == "error":
                        reply = {"id": frame["id"], "error": {"code": -32601, "message": self.private}}
                    if self.mode == "change":
                        await ws.send(
                            json.dumps({"method": "account/updated", "params": {"authMode": "apiKey"}})
                        )
                    if self.mode in ("change", "notice"):
                        await ws.send(json.dumps(READY))
                    if self.mode == "notice":
                        await ws.send(
                            json.dumps(
                                {
                                    "id": 31,
                                    "method": "item/commandExecution/requestApproval",
                                    "params": {"threadId": ACTIVE},
                                }
                            )
                        )
                        await ws.send(
                            json.dumps({"method": "thread/started", "params": {"threadId": ACTIVE}})
                        )
                if method == self.block:
                    self.held.append((ws, json.dumps(reply)))
                else:
                    await ws.send(json.dumps(reply))
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)

    def verify(self):
        check(not self.unexpected and not self.responses, "unexpected operation")
        check(not self.commands or self.commands == ["/usr/bin/id -u"], "unexpected SSH command")
        check(len(self.auth) == 1 and set(self.paths) == {self.expected_path}, "SSH authorization")
        check(not self.calls("thread/resume") and not self.calls("turn/interrupt"), "native mutation")
        for ws in self.history:
            check(
                set(self.routes[ws])
                <= {"initialize", "initialized", "account/read", "accountSession/list", ITEMS},
                "history whitelist",
            )
        if self.primary:
            check(ITEMS not in self.routes[self.primary], "primary read")


def transcript(base, ident=ACTIVE):
    return f"{base}/threads/{ident}/transcript"


def page(response, host, ident=ACTIVE):
    text = success(response)["turns"][0]["items"][0]["text"]
    check(text == host.private + ident, "missing item")


async def limits(client, host, base):
    path = transcript(base)
    host.mode = "reduce"
    first = await client.get(path)
    rows = host.child_pages
    check([p["limit"] for _, p in rows] == [4, 2, 1], "whole-page reduction")
    check(
        len({ws for ws, _ in rows}) == 3 and all(p | {"limit": 4} == rows[0][1] for _, p in rows),
        "same item position",
    )
    page(first, host)
    host.mode = "error"
    failed = await client.get(path)
    check(
        failed.status_code == 503 and len(rows) == 4 and host.private not in failed.text,
        "ordinary error retried",
    )
    host.mode = "large"
    failed = await client.get(path)
    check(failed.status_code == 409 and host.private not in failed.text, "oversize refusal")
    check([p["limit"] for _, p in rows[4:]] == [4, 2, 1], "bounded retry")
    host.mode = None
    page(await client.get(path), host)
    check(rows[-1][0] != rows[-2][0], "retired oversized channel")


async def binding(client, host, base):
    path = transcript(base)
    host.mode = "managed"
    page(await client.get(path), host)
    check(len(host.calls("accountSession/list")) == 1, "managed identity not verified")
    host.mode = "notice"
    page(await client.get(path), host)
    check(len(host.history) == 1, "routing notice retired identity")
    host.mode = "change"
    rejected = await client.get(path)
    check(
        rejected.status_code == 503
        and host.private not in rejected.text
        and "账号" in rejected.json()["detail"],
        "stale reply",
    )
    host.mode = None
    page(await client.get(path), host)
    check(len(host.history) == 2, "unchanged channel after account change")
    old = host.child_pages[-1][0]
    await old.send(json.dumps(READY | {"id": 17}))
    await asyncio.sleep(0.1)
    page(await client.get(path), host)
    check(len(host.history) == 3 and host.child_pages[-1][0] != old, "idle change missed")


async def serialized(client, host, base):
    first = transcript(base)
    second = transcript(base, SAVED)
    host.block = ITEMS
    running = asyncio.create_task(client.get(first))
    await host.wait(1)
    queued = asyncio.create_task(client.get(second))
    await until(lambda: any(p["threadId"] == SAVED for p in host.calls("thread/turns/list")))
    await asyncio.sleep(0.15)
    check(len(host.held) == 1 and not queued.done(), "concurrent history reads")
    await cancel(queued)
    # HTTP cancellation reaches the loopback server independently of
    # the synthetic WebSocket. Keep the first reply held for that interval.
    await asyncio.sleep(0.15)
    check(len(host.held) == 1, "cancelled request dispatched")
    await host.release()
    page(await running, host)
    check(len(host.child_pages) == 1 and len(host.history) == 1, "cancelled waiter disrupted first call")
    abandoned = asyncio.create_task(client.get(first))
    await host.wait(1)
    channel, _ = host.held.pop()
    await cancel(abandoned)
    await until(lambda: channel not in host.clients)
    host.block = None
    page(await client.get(second), host, SAVED)
    check(len(host.history) == 2 and host.child_pages[-1][0] != channel, "abandoned channel reused")


async def late(client, host, base, *, timeout=False):
    abandoned = asyncio.create_task(client.get(transcript(base)))
    await asyncio.wait_for(host.opened.wait(), 4)
    if timeout:
        rejected = await abandoned
        check(
            rejected.status_code == 503 and "握手" in rejected.json()["detail"],
            "history connect timeout",
        )
    else:
        await cancel(abandoned)
    await asyncio.sleep(0.1)
    fresh = asyncio.create_task(client.get(transcript(base, SAVED)))
    try:
        await until(lambda: any(p["threadId"] == SAVED for p in host.calls("thread/turns/list")))
        await asyncio.sleep(0.15)
        check(len(host.paths) == 2 and not fresh.done(), "parallel open while SSH confirmation pending")
    finally:
        host.release_open.set()
    page(await fresh, host, SAVED)
    check(
        len(host.paths) == 3 and len(host.history) == 1 and len(host.child_pages) == 1,
        "late open initialized",
    )


async def opening_timeout(client, host, base):
    await late(client, host, base, timeout=True)


async def cache(client, host, base):
    pref = base + "/preferences"
    view = success(await client.get(pref))

    def calls():
        return len(host.calls("account/read"))

    before = calls()
    for _ in range(2):
        check(success(await client.get(pref))["scope"] == view["scope"], "private scope changed")
    check(calls() == before, "ordinary identity cache missed")
    success(
        await client.patch(
            pref,
            json=dict(
                connectionEpoch=view["epoch"],
                scope=view["scope"],
                revision=view["revision"],
                data={"pins": []},
            ),
        )
    )
    check(calls() > before, "write reused cached identity")
    host.block = "account/read"
    tasks = [asyncio.create_task(client.get(f"{base}/operations/{uuid4()}")) for _ in range(5)]
    try:
        await host.wait(4)
        await asyncio.sleep(0.15)
        check(len(host.held) == 4 and not any(t.done() for t in tasks), "fresh identity budget")
        await host.release(2)
        await host.wait(4)
        while host.held:
            await host.release(-1)
        check(all(r.status_code == 404 for r in await asyncio.gather(*tasks)), "unknown receipt")
    finally:
        host.block = None
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def custom(client, host, base):
    attempt = await client.post(base + "/connect", json=host.enrollment(False)["credential"])
    check(attempt.status_code == 202, "bound target admission")
    await asyncio.wait_for(host.opened.wait(), 4)
    await until(lambda: not host.channels)
    check(
        host.paths == [host.expected_path]
        and success(await client.get(base + "/status"))["state"] != "online",
        "unexpected publication",
    )


async def run(root, binary, dist, exercise):
    host = History(root)
    port = free_port()
    original = asyncssh.SSHServerConnection.forward_unix_connection
    if exercise == custom:
        host.expected_path = "/fixture/custom.sock"

    async def forward(connection, path):
        check(path == str(host.path), "only the synthetic Unix socket")
        if exercise == custom:
            host.opened.set()
            raise asyncssh.ChannelOpenError(asyncssh.OPEN_CONNECT_FAILED, "fixture")
        if exercise in (late, opening_timeout) and len(host.paths) == 2:
            host.opened.set()
            await host.release_open.wait()
        return await original(connection, path)

    # The late open must close before a WebSocket handshake. Avoid emitting
    # the expected empty request traceback from that one synthetic server.
    logger = logging.Logger("fixture")
    if exercise in (late, opening_timeout):
        logger.addFilter(lambda record: record.getMessage() != "opening handshake failed")
    async with unix_serve(host.handle, path=str(host.path), logger=logger), host.listen(native=True):
        with patch.object(asyncssh.SSHServerConnection, "forward_unix_connection", forward):
            service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
            with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
                async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as client:
                    owner = await rotate(client, initial, secrets.token_urlsafe(24))
                    if exercise == custom:
                        with db:
                            base = authorize(db, owner, host)
                        await custom(client, host, base)
                    else:
                        view = success(await client.post(ENROLL, json=host.enrollment(False)))
                        base = "targets/" + view["targetId"]
                        await exercise(client, host, base)
                        current = success(await client.get(base + "/status"))
                        check(
                            current["state"] == "online"
                            and current["connectionEpoch"] == view["connectionEpoch"],
                            "primary interrupted",
                        )
                        success(
                            await client.post(
                                base + "/disconnect", json={"connectionEpoch": view["connectionEpoch"]}
                            )
                        )
                    await until(lambda: not host.channels and not host.clients)
                    host.verify()
    print("PASS", "Rust" if binary else "Python", exercise.__name__, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    cases = {f.__name__: f for f in [limits, binding, serialized, late, opening_timeout, cache, custom]}
    parser.add_argument("--case", choices=tuple(cases), action="append")
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for name in args.case or cases:
            with tempfile.TemporaryDirectory() as directory, private_environment(Path(directory)):
                asyncio.run(run(Path(directory), binary, args.dist.resolve(strict=True), cases[name]))
    finish()
