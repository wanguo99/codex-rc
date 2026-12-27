"""Disposable loopback catalog pressure, cancellation and redacted read faults."""

import argparse
import asyncio
from contextlib import suppress
import json
from pathlib import Path
import re
import secrets
import signal
import tempfile
from time import monotonic
from uuid import UUID, uuid4

from websockets.exceptions import ConnectionClosed

from rust_cli import auth_check, free_port, start
from rust_diff import private_environment
from rust_fixture import ACTIVE, ENROLL, PIN_SETTING, login, success
from test_rust_accounts import rotate
from test_rust_intent import IntentHost


class Reads(IntentHost):
    def __init__(self, root):
        super().__init__(root)
        self.pause = False
        self.held = []
        self.fault = None
        self.private = secrets.token_hex(16)

    async def handle(self, ws):
        self.clients.add(ws)
        try:
            async for raw in ws:
                frame = json.loads(raw)
                self.frames.append(frame)
                method = frame.get("method")
                if not method or "id" not in frame:
                    continue
                params = frame.get("params", {})
                reply = {"id": frame["id"]}
                if (
                    method == "thread/list"
                    and self.pause
                    and params.get("searchTerm", "").startswith(self.private + "-")
                ):
                    self.held.append((ws, reply, params))
                    continue
                if method == "thread/items/list" and self.fault:
                    if self.fault == "invalid_response":
                        reply["result"] = {"data": self.private}
                    elif self.fault == "items_list_unavailable":
                        reply["error"] = {"code": -32601, "message": "thread/items/list is not supported yet"}
                    elif self.fault == "oversize":
                        await ws.close(code=1009)
                        return
                    elif self.fault == "timeout":
                        continue
                    else:
                        reply["error"] = {"code": -32601, "message": self.private, "data": params}
                else:
                    reply["result"] = await self.rpc(ws, method, params)
                await ws.send(json.dumps(reply))
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)

    async def wait_held(self, count):
        async with asyncio.timeout(3):
            while len(self.held) != count:
                await asyncio.sleep(0.01)

    async def release(self):
        ws, reply, params = self.held.pop(0)
        reply["result"] = await self.rpc(ws, "thread/list", params)
        await ws.send(json.dumps(reply))


def failure(response, status, code, detail):
    assert response.status_code == status, response.status_code
    error = response.json()
    assert set(error) == {"requestId", "code", "detail"}
    assert error["code"] == code and detail in error["detail"]
    assert UUID(error["requestId"]).version == 4
    return error["requestId"]


async def exercise(client, other, host):
    value = success(await client.post(ENROLL, json=host.enrollment()))
    assert value["state"] == "online"
    path = "targets/" + value["targetId"]
    history = path + "/threads"
    transcript = f"{history}/{ACTIVE}/transcript"

    def query():
        # Identical pages may share native work. Reserve four distinct calls.
        return asyncio.create_task(client.get(history, params={"search": f"{host.private}-{uuid4()}"}))

    async def snapshots(epoch):
        pending = success(await client.get(f"{path}/pending"))
        active = success(await client.get(f"{path}/active-threads"))
        assert pending["complete"] and pending["epoch"] == active["epoch"] == epoch
        assert pending["targetId"] == active["targetId"] == value["targetId"]
        assert [item["threadId"] for item in pending["items"] if item["pendingCount"]] == [ACTIVE]
        assert active["loadedComplete"] and active["loadedIds"] == [ACTIVE]
        assert [item["id"] for item in active["threads"] if item["attached"]] == [ACTIVE]

    host.pause = True
    readers = [query() for _ in range(4)]
    try:
        await host.wait_held(4)
        assert len({params["searchTerm"] for _, _, params in host.held}) == 4
        before = len(host.calls("thread/list"))
        await snapshots(value["connectionEpoch"])
        for view in ("pending", "active-threads", "threads"):
            hidden = await other.get(f"{path}/{view}")
            assert hidden.status_code == 404 and ACTIVE not in hidden.text
        assert len(host.calls("thread/list")) == before
        start_wait = monotonic()
        busy = await query()
        elapsed = monotonic() - start_wait
        assert 1.45 <= elapsed < 3, elapsed
        limited = failure(busy, 429, "HTTP_429", "环境读取请求过多")
        assert busy.headers.get("retry-after") == "1" and len(host.held) == 4
        queued = query()
        readers.append(queued)
        await asyncio.sleep(0.1)
        assert not queued.done() and len(host.held) == 4
        readers[0].cancel()
        with suppress(asyncio.CancelledError):
            await readers[0]
        # No upstream result was sent. Client cancellation alone must free
        # the permit, without closing the shared synthetic App Server socket.
        await host.wait_held(5)
        assert len({params["searchTerm"] for _, _, params in host.held}) == 5
        host.pause = False
        while host.held:
            await host.release()
        for response in await asyncio.gather(*readers[1:]):
            assert response.status_code == 200
    finally:
        for task in readers:
            task.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
    print(
        f"PASS target wait {elapsed:.3f}s, authorized snapshots, cancellation, late results and Retry-After 1"
    )

    recorded = {limited: ("threads", "429", "target", "-")}
    for reason, detail, samples in [
        ("invalid_response", "历史消息返回格式异常", 4),
        ("rpc", "历史消息暂时无法从 Codex 获取", 1),
        ("items_list_unavailable", "历史消息暂不支持按条分页读取", 1),
        ("timeout", "历史消息读取超时", 1),
    ]:
        host.fault = reason
        for index in range(samples):
            # The native read itself has a 20 s deadline. Observe the service's
            # refusal instead of racing it with the same HTTP client deadline.
            response = await client.get(transcript, timeout=26)
            request_id = failure(response, 503, "TARGET_READ_UNAVAILABLE", detail)
            assert host.private not in response.text
            if index < 2:
                recorded[request_id] = ("transcript", "503", "-", reason)
        host.fault = None
        assert (await client.get(transcript)).status_code == 200
    host.pause = True
    readers = [query() for _ in range(4)]
    try:
        await host.wait_held(4)
        readers.append(query())
        await asyncio.sleep(0.1)
        assert len(host.held) == 4 and not readers[-1].done()
        disconnected = await client.post(
            path + "/disconnect", json={"connectionEpoch": value["connectionEpoch"]}
        )
        assert success(disconnected)["manuallyDisconnected"]
        responses = await asyncio.gather(*readers)
        assert all(r.status_code == 409 for r in responses), [r.status_code for r in responses]
        assert len(host.held) == 4
        stale = {r.json()["requestId"] for r in responses}
    finally:
        for task in readers:
            task.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
    print("PASS in-flight and queued readers cannot cross a connection epoch")
    attempt = await client.post(path + "/reconnect", json={"operationId": str(uuid4())})
    assert attempt.status_code == 202
    reconnect = success(attempt)
    assert reconnect["connectionEpoch"] and reconnect["connectionEpoch"] != value["connectionEpoch"]
    async with asyncio.timeout(8):
        status = reconnect
        while status["state"] == "connecting":
            await asyncio.sleep(0.05)
            status = success(await client.get(path + "/status"))
    assert status["state"] == "online" and status["connectionEpoch"] == reconnect["connectionEpoch"]
    # None of the old requests may take a slot on the replacement connection.
    host.held.clear()
    await snapshots(reconnect["connectionEpoch"])
    readers = [query() for _ in range(4)]
    try:
        await host.wait_held(4)
        assert len({params["searchTerm"] for _, _, params in host.held}) == 4
        host.pause = False
        while host.held:
            await host.release()
        for response in await asyncio.gather(*readers):
            assert success(response)["epoch"] == reconnect["connectionEpoch"]
    finally:
        for task in readers:
            task.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
    host.fault = "oversize"
    request_id = failure(await client.get(transcript), 409, "HTTP_409", "原终端")
    recorded[request_id] = ("transcript", "409", "-", "-")
    return recorded, stale


async def check(binary, root):
    profile = root / "rc.toml"
    state = root / "state"
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Reads(root).listen() as host:
        profile.write_text(
            f"port={port}\nconfig_dir='state'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
        )
        with start(binary, profile) as initial:
            password = auth_check(url, state, initial)
        process = await asyncio.create_subprocess_exec(
            str(binary),
            "-c",
            str(profile),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            await asyncio.wait_for(process.stdout.readuntil(b"is available"), timeout=10)
            async with login(url, state, password) as client:
                temporary = secrets.token_urlsafe(24)
                success(
                    await client.post("admin/users", json={"username": "outsider", "password": temporary})
                )
                async with login(url, state, temporary, "outsider") as other:
                    await rotate(other, temporary, secrets.token_urlsafe(24))
                    expected, stale = await exercise(client, other, host)
        finally:
            if process.returncode is None:
                process.send_signal(signal.SIGINT)
            _, stderr = await asyncio.wait_for(process.communicate(), timeout=12)
        assert process.returncode == 0
        count = 0
        for line in stderr.decode().splitlines():
            if not line.startswith("Workspace read failed"):
                continue
            match = re.fullmatch(
                r"Workspace read failed view=([a-z_]+) status=(\d+) limit=([a-z_-]+) "
                r"request_id=([0-9a-f-]{36}) suppressed=0 reason=([a-z_-]+)",
                line,
            )
            assert match and host.private not in line
            view, status, limit, request, reason = match.groups()
            if request in stale:
                assert (view, status, limit, reason) == ("threads", "409", "-", "-")
                stale.clear()
            else:
                assert expected.pop(request, None) == (view, status, limit, reason)
            count += 1
        assert not expected and not stale and count == 8
    print("PASS safe failures, RPC timeout, unique request IDs, transcript sampling, redacted logs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="rc-reads-", dir="/tmp") as directory:
        root = Path(directory)
        with private_environment(root):
            asyncio.run(check(binary, root))
