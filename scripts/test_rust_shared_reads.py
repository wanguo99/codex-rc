"""P0-04E. Count in-flight page reads across two HTTPS clients on one synthetic SSH target."""

import argparse
import asyncio
from contextlib import asynccontextmanager, closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_control import ControlFixture


class Host(ControlFixture):
    def __init__(self, root):
        super().__init__(root)
        self.saved = {ACTIVE, SAVED}
        self.private = secrets.token_hex(16)
        self.held = []
        self.block = None
        self.history = set()

    @staticmethod
    def kind(frame):
        if frame.get("method") == "thread/list":
            params = frame["params"]
            if params.get("searchTerm") and "includedThreadIds" not in params:
                return "catalog"
            if params.get("includedThreadIds") == [ACTIVE]:
                return "membership"
        return frame.get("method")

    async def handle(self, ws):
        # Keep reading the same socket while a reply is withheld, including
        # when a previous HTTP reader has already disconnected.
        class Gate:
            async def __aiter__(gate):
                async for raw in ws:
                    frame = json.loads(raw)
                    if frame.get("method") == "initialize" and frame["params"]["capabilities"] == {
                        "experimentalApi": True
                    }:
                        self.history.add(ws)
                    gate.kind = self.kind(frame)
                    yield raw

            async def send(gate, data):
                if self.block and gate.kind == self.block:
                    self.held.append((ws, data))
                else:
                    await ws.send(data)

        await super().handle(Gate())

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("searchTerm") and "includedThreadIds" not in params:
            check(params["currentAccountOnly"] and not params["archived"], "catalog scope")
            older = params.get("cursor")
            check(older in (None, "more"), "native catalog position")
            item = SAVED if older or params["searchTerm"] == "different" else ACTIVE
            return {"data": [self.meta(item)], "nextCursor": None if older else "more"}
        if method == "thread/turns/list":
            older = params.get("cursor")
            check(older in (None, "older"), "native transcript position")
            turn = params["threadId"] + ("-old" if older else "")
            return {
                "data": [{"id": turn, "status": "completed", "itemsView": "notLoaded", "items": []}],
                "nextCursor": None if older else "older",
            }
        if method == "thread/items/list":
            turn = params["turnId"]
            item = {"id": "reply", "type": "agentMessage", "text": self.private + turn}
            return {"data": [{"turnId": turn, "item": item}]}
        return await super().rpc(ws, method, params)

    async def wait(self, count):
        async with asyncio.timeout(3):
            while len(self.held) < count:
                await asyncio.sleep(0.01)
        check(len(self.held) == count, f"unexpected {self.block} concurrency")

    async def release(self, index=0, *, fail=False):
        ws, raw = self.held.pop(index)
        if fail and ws in self.history and ws.close_code is not None:
            # Python retires the dedicated history socket on cancellation.
            return
        if fail:
            raw = json.dumps(
                {"id": json.loads(raw)["id"], "error": {"code": -32001, "message": self.private}}
            )
        await ws.send(raw)


async def cancel(*tasks):
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    check(all(task.cancelled() for task in tasks), "HTTP reader already completed")


@asynccontextmanager
async def blocked(host, kind, count):
    start = len(host.frames)
    tasks = []
    host.block = kind

    def read(client, path, params=None):
        task = asyncio.create_task(client.get(path, params=params))
        tasks.append(task)
        return task

    try:
        yield read
        check(not host.held and all(task.done() for task in tasks), "unfinished reads")
        transcript = ["thread/items/list", "thread/turns/list"]
        for rpc in transcript if kind in transcript else [kind]:
            calls = sum(host.kind(frame) == rpc for frame in host.frames[start:])
            check(calls == count, f"{rpc} expected {count} got {calls}")
    finally:
        host.block = None
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def pages(host, db, clients, path, catalog):
    primary, peer = clients
    device = (peer.headers["X-RC-Device"],)
    kind = "catalog" if catalog else "thread/items/list"
    params = {"search": "match"} if catalog else {}

    def verify(response, ident=ACTIVE):
        page = success(response)
        if catalog:
            check([row["id"] for row in page["threads"]] == [ident], "wrong catalog page")
        else:
            check(page["turns"][0]["items"][0]["text"] == host.private + ident, "wrong transcript")
        return page.get("nextCursor")

    async def same(read, queries=(params, params)):
        first = read(primary, path, queries[0])
        await host.wait(1)
        # Expire only the synthetic last-seen timestamp to observe that the
        # second request reached authentication before cancelling the first.
        db.execute("UPDATE devices SET last_seen=0 WHERE id=?", device)
        second = read(peer, path, queries[1])
        async with asyncio.timeout(3):
            while not db.execute("SELECT last_seen FROM devices WHERE id=?", device).fetchone()[0]:
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.12)
        check(not first.done() and not second.done() and len(host.held) == 1, f"unshared {kind}")
        return first, second

    async with blocked(host, kind, 1) as read:
        pair = await same(read)
        await host.release()
        tokens = [verify(r) for r in await asyncio.gather(*pair)]
        check(all(tokens), "missing cursors")
        older = [dict(params, cursor=token) for token in tokens]

    # Each reader uses its own signed cursor for the same native position.
    async with blocked(host, kind, 1) as read:
        pair = await same(read, older)
        # A valid position for another scope must be rejected independently
        # while both legitimate readers are still waiting for the page.
        if catalog:
            denied = await peer.get(path, params=dict(older[1], search="different"))
        else:
            denied = await peer.get(path.replace(ACTIVE, SAVED), params=older[1])
        check(denied.status_code == 409 and host.private not in denied.text, "cross-scope cursor")
        await host.release()
        for result in await asyncio.gather(*pair):
            check(not verify(result, SAVED if catalog else ACTIVE + "-old"), "extra page")

    differences = [(path, older[1], SAVED if catalog else ACTIVE + "-old")]
    if catalog:
        differences += [(path, {"search": "different"}, SAVED), (path, dict(params, limit=10), ACTIVE)]
    else:
        differences.append((path.replace(ACTIVE, SAVED), params, SAVED))
    for other, query, ident in differences:
        # Python serializes item reads on a separate history socket. Hold the
        # initial turn lookup instead to observe simultaneous distinct pages.
        async with blocked(host, kind if catalog else "thread/turns/list", 2) as read:
            first = read(primary, path, params)
            await host.wait(1)
            second = read(peer, other, query)
            await host.wait(2)
            await host.release(1)
            verify(await second, ident)
            check(not first.done(), "unrelated response completed first request")
            await host.release()
            verify(await first)

    async with blocked(host, kind, 4 if catalog else 1) as read:
        first, second = await same(read)
        if catalog:
            # Even readers sharing work have individual admission slots.
            # Two shared and two distinct readers occupy all four slots.
            extra = [read(peer, path, {"search": query}) for query in ("left", "right")]
            await host.wait(3)
            extra.append(read(peer, path, {"search": "queued"}))
            await asyncio.sleep(0.12)
            check(len(host.held) == 3 and not extra[-1].done(), "reader missing from budget")
        await cancel(first)
        if catalog:
            await host.wait(4)
            while len(host.held) > 1:
                await host.release(1)
            for result in await asyncio.gather(*extra):
                verify(result)
        else:
            await asyncio.sleep(0.12)
        check(not second.done(), "lost remaining reader")
        await host.release()
        verify(await second)

    async with blocked(host, kind, 2) as read:
        await cancel(*await same(read))
        await asyncio.sleep(0.12)
        fresh = read(primary, path, params)
        await host.wait(2)
        await host.release(1)
        verify(await fresh)
        await host.release(fail=True)

    async with blocked(host, kind, 1) as read:
        pair = await same(read)
        await host.release(fail=True)
        ids = set()
        message = (
            "暂时无法读取此环境的 Codex 数据。" if catalog else "历史消息暂时无法从 Codex 获取，请稍后重试。"
        )
        for response in await asyncio.gather(*pair):
            check(response.status_code == 503 and host.private not in response.text, "unsafe native failure")
            error = response.json()
            check(set(error) == {"requestId", "code", "detail"}, "error fields")
            check(
                error["code"] == "TARGET_READ_UNAVAILABLE" and error["detail"] == message,
                "native failure reason",
            )
            request_id = UUID(error["requestId"])
            check(request_id.version == 4, "missing request ID")
            ids.add(request_id)
        check(len(ids) == 2, "reused request ID")

    if not catalog:
        async with blocked(host, kind, 1) as read:
            first, second = await same(read)
            db.execute("UPDATE devices SET revoked_at=unixepoch() WHERE id=?", device)
            await host.release()
            verify(await first)
            denied = await second
            check(denied.status_code in (401, 403) and host.private not in denied.text, "revoked reader")
    print(f"PASS {kind} shared pages, independent queries, cancellation, fresh retry and failure IDs")


async def control(host, client, path):
    # Occupy the four target read slots. A new control read must get through
    # before any of the four original native replies arrives.
    async with blocked(host, "membership", 5) as read:
        group = [read(client, path) for _ in range(4)]
        await host.wait(4)
        await cancel(*group)
        fresh = read(client, path)
        await host.wait(5)
        await host.release(4)
        check(success(await fresh)["thread"]["id"] == ACTIVE, "wrong control page")
        while host.held:
            await host.release()


async def exercise(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Host(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            server as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, isolation_level=None)) as db,
        ):
            async with login(url, cert.parent, initial) as phone:
                password = secrets.token_urlsafe(24)
                await rotate(phone, initial, password)
                async with login(url, cert.parent, password) as desktop:
                    check(phone.headers["X-RC-Device"] != desktop.headers["X-RC-Device"], "same device")
                    target = success(await phone.post(ENROLL, json=host.enrollment(False)))
                    base = f"targets/{target['targetId']}"
                    threads = base + "/threads"
                    await pages(host, db, (phone, desktop), threads, True)
                    await control(host, phone, f"{threads}/{ACTIVE}/control")
                    await pages(host, db, (phone, desktop), f"{threads}/{ACTIVE}/transcript", False)
                    status = success(await phone.get(base + "/status"))
                    check(
                        status["state"] == "online"
                        and status["connectionEpoch"] == target["connectionEpoch"],
                        "channel lost",
                    )
                    for method in ("turn/interrupt", "thread/resume", "turn/start", "turn/steer"):
                        check(not host.calls(method), f"unexpected {method}")
                    check(not host.unexpected, "unexpected native method")
    print("PASS control cancellation, device revocation, unchanged connection epoch and no native writes")


def run(binary, dist):
    print("Rust" if binary else "Python", flush=True)
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        asyncio.run(exercise(Path(tmp), binary, dist))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        run(binary, args.dist.resolve(strict=True))
    finish()
