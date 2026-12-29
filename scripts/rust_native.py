"""Exercise two clients of a disposable native Codex with an offline provider."""

import asyncio
import json
import os
from contextlib import asynccontextmanager, suppress
from uuid import uuid4

from websockets.asyncio.client import unix_connect

from rust_fixture import Fixture, private_codex, login, success, eventually, workbench
from rust_cli import start, free_port, auth_check
from rust_contract import finish


class Provider:
    def __init__(self):
        self.requests = 0
        self.streaming = asyncio.Event()
        self.release = asyncio.Event()

    async def serve(self, r, w):
        try:
            async with asyncio.timeout(10):
                headers = (await r.readuntil(b"\r\n\r\n")).decode("latin-1").lower().splitlines()
                if not headers[0].startswith("post /v1/responses "):
                    w.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    await w.drain()
                    return
                length = int(next(h.split(": ")[1] for h in headers if h.startswith("content-length: ")))
                assert length < 4_000_000
                await r.readexactly(length)
                self.requests += 1
                n = self.requests
                w.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n")

                def emit(kind, **attrs):
                    obj = json.dumps({"type": "response." + kind, **attrs})
                    w.write(("event: response." + kind + "\ndata: " + obj + "\n\n").encode())

                response = {"id": f"response_{n}", "object": "response", "status": "in_progress"}
                emit("created", response=response)
                if n == 1:
                    arguments = {
                        "questions": [
                            {
                                "id": "color",
                                "header": "Color",
                                "question": "Choose a color",
                                "options": [
                                    {"label": "Blue", "description": "The first option"},
                                    {"label": "Red", "description": "The second option"},
                                ],
                            }
                        ]
                    }
                    item = {
                        "type": "function_call",
                        "id": "fc_1",
                        "call_id": "call_1",
                        "name": "request_user_input",
                        "arguments": json.dumps(arguments),
                    }
                    emit("output_item.added", output_index=0, item={**item, "arguments": ""})
                elif n == 2:
                    # A non-existent fixture command. The only decision tested is cancel.
                    arguments = {
                        "cmd": "codex_rc_fixture_nonexistent",
                        "sandbox_permissions": "require_escalated",
                        "justification": "Offline fixture for cancellation",
                    }
                    item = {
                        "type": "function_call",
                        "id": "fc_2",
                        "call_id": "call_2",
                        "name": "exec_command",
                        "arguments": json.dumps(arguments),
                    }
                    emit("output_item.added", output_index=0, item={**item, "arguments": ""})
                else:
                    if n == 3:
                        self.streaming.set()
                        await self.release.wait()
                    text = "Offline response " + str(n)
                    item = {"type": "message", "role": "assistant", "id": f"msg_{n}", "content": []}
                    emit("output_item.added", output_index=0, item=item)
                    emit(
                        "output_text.delta",
                        output_index=0,
                        item_id=item["id"],
                        content_index=0,
                        delta=text[:8],
                    )
                    await w.drain()
                    await asyncio.sleep(0.15)
                    emit(
                        "output_text.delta",
                        output_index=0,
                        item_id=item["id"],
                        content_index=0,
                        delta=text[8:],
                    )
                    item["content"] = [{"type": "output_text", "text": text}]
                emit("output_item.done", output_index=0, item=item)
                emit("completed", response={**response, "status": "completed", "output": [item]})
                await w.drain()
        except ConnectionError:
            # Steering may cancel the preceding HTTP stream.
            pass
        finally:
            w.close()
            with suppress(ConnectionError):
                await w.wait_closed()


@asynccontextmanager
async def offline_provider():
    provider = Provider()
    async with await asyncio.start_server(provider.serve, "127.0.0.1", 0) as http:
        port = http.sockets[0].getsockname()[1]
        args = []
        for value in [
            'model_provider="fixture"',
            'model="gpt-5"',
            'model_providers.fixture.name="Fixture"',
            f'model_providers.fixture.base_url="http://127.0.0.1:{port}/v1"',
            'model_providers.fixture.wire_api="responses"',
            "model_providers.fixture.requires_openai_auth=false",
        ]:
            args += ["-c", value]
        yield args, provider


class Peer:
    def __init__(self, ws):
        self.ws = ws
        self.events = []

    async def wait(self, check):
        async with asyncio.timeout(15):
            async for frame in self.ws:
                data = json.loads(frame)
                if "method" in data:
                    self.events.append(data)

                if check(data):
                    return data
        raise AssertionError("Native client disconnected")

    async def call(self, method, params):
        op = str(uuid4())
        await self.ws.send(json.dumps({"id": op, "method": method, "params": params}))
        result = await self.wait(lambda frame: frame.get("id") == op)
        assert "result" in result, (method, result.get("error", {}).get("code"))
        return result["result"]


@asynccontextmanager
async def proxy_bridge(host, server, expected):
    cli, home, env = server
    active = set()
    count = 0

    async def relay(r, w):
        nonlocal count
        count += 1
        proc = await asyncio.create_subprocess_exec(
            cli,
            "app-server",
            "proxy",
            cwd=home,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        active.add(proc)

        async def copy(source, sink):
            while chunk := await source.read(65536):
                sink.write(chunk)
                await sink.drain()

        tasks = [asyncio.create_task(copy(r, proc.stdin)), asyncio.create_task(copy(proc.stdout, w))]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            w.close()
            proc.stdin.close()
            if proc.returncode is None:
                proc.terminate()
            await proc.wait()
            active.discard(proc)

    bridge = host.root / "bridge.sock"
    async with await asyncio.start_unix_server(relay, path=bridge):
        host.path = bridge
        try:
            yield
            assert count == expected
        finally:
            for proc in list(active):
                if proc.returncode is None:
                    proc.terminate()
                await proc.wait()


async def exercise(root):
    host = Fixture(root)
    cwd = root / "workspace"
    cwd.mkdir()
    async with (
        offline_provider() as (flags, model),
        private_codex(
            host, flags=flags, standard_socket=True, loopback=os.getenv("RC_FIXTURE_WS") == "1"
        ) as server,
    ):
        async with unix_connect(str(host.path), uri="ws://localhost/", proxy=None) as ws:
            peer = Peer(ws)
            await peer.call(
                "initialize",
                {
                    "clientInfo": {"name": "offline-fixture", "version": "1"},
                    "capabilities": {"experimentalApi": True, "requiredHumanApproval": True},
                },
            )
            await ws.send(json.dumps({"method": "initialized"}))
            tid = (await peer.call("thread/start", {"cwd": str(cwd)}))["thread"]["id"]
            turn = await peer.call(
                "turn/start",
                {
                    "threadId": tid,
                    "input": [{"type": "text", "text": "Fixture only"}],
                    "collaborationMode": {"mode": "plan", "settings": {"model": "gpt-5"}},
                },
            )
            request = await peer.wait(
                lambda e: e.get("method") in ("item/tool/requestUserInput", "turn/completed")
            )
            assert request["method"] == "item/tool/requestUserInput"
            assert request["params"]["turnId"] == turn["turn"]["id"]
            assert model.requests == 1
            async with proxy_bridge(host, server, 2), host.listen(native=True):
                profile = root / "config.toml"
                port = free_port()
                url = f"https://127.0.0.1:{port}"
                profile.write_text(
                    f"port={port}\nconfig_dir='isolated'\nssh_known_hosts='known_hosts'\nssh_direct_only=true\n"
                )
                with start("codex-rc", profile) as initial:
                    data = root / "isolated"
                    password = auth_check(url, data, initial)
                    async with login(url, data, password) as c:
                        status = success(await c.post("enroll-ssh", json=host.enrollment(remember=False)))
                        target = "targets/" + status["targetId"]
                        epoch = status["connectionEpoch"]
                        loaded = success(await c.get(target + "/active-threads"))["loadedIds"]

                        assert tid in loaded
                        path = target + "/threads/" + tid

                        async def pending():
                            items = success(await c.get(path + "/interactions"))["pending"]
                            return items[0] if items else None

                        prompt = await eventually(pending, 3)
                        assert prompt["method"] == request["method"]
                        print("PASS: official app-server proxy, persisted running session, question replay")
                        reply = {
                            "connectionEpoch": epoch,
                            "operationId": str(uuid4()),
                            "contextVersion": prompt["contextVersion"],
                            "answers": {"color": ["Blue"]},
                        }
                        receipt = success(
                            await c.post(path + "/interactions/" + prompt["key"] + "/responses", json=reply)
                        )
                        assert receipt["state"] in ["confirmed", "awaiting_confirmation"]
                        command = await peer.wait(
                            lambda e: (
                                e.get("method") in ("item/commandExecution/requestApproval", "turn/completed")
                            )
                        )
                        assert any(
                            e["method"] == "serverRequest/resolved"
                            and e["params"]["requestId"] == request["id"]
                            for e in peer.events
                        )
                        assert (
                            model.requests == 2
                            and command["method"] == "item/commandExecution/requestApproval"
                        )
                        print("PASS: response and native resolution synchronized across clients")
                        current = await eventually(pending)
                        assert current["method"] == command["method"]
                        success(await c.post(target + "/disconnect", json={"connectionEpoch": epoch}))
                        reconnect = success(
                            await c.post(
                                target + "/connect", json=host.enrollment(remember=False)["credential"]
                            )
                        )
                        assert reconnect["connectionEpoch"] != epoch
                        epoch = reconnect["connectionEpoch"]
                        again = await eventually(pending, 3)
                        assert again["method"] == current["method"] and again["key"] != current["key"]
                        assert "cancel" in again["options"]
                        assert set(again["options"]) <= {
                            d for d in command["params"]["availableDecisions"] if isinstance(d, str)
                        }
                        decision = {
                            "connectionEpoch": epoch,
                            "operationId": str(uuid4()),
                            "contextVersion": again["contextVersion"],
                            "choice": "cancel",
                        }
                        receipt = success(
                            await c.post(path + "/interactions/" + again["key"] + "/responses", json=decision)
                        )
                        assert receipt["state"] in ["confirmed", "awaiting_confirmation"]
                        await peer.wait(lambda e: e.get("method") == "turn/completed")
                        assert any(
                            e["method"] == "serverRequest/resolved"
                            and e["params"]["requestId"] == command["id"]
                            for e in peer.events
                        )
                        assert not await pending()
                        print("PASS: native approval replay and cancellation after reconnect")

                        async def control():
                            return success(await c.get(path + "/control"))

                        async def send(text, expected):
                            state = await control()
                            assert state["thread"]["activeTurnId"] == expected
                            payload = {
                                "connectionEpoch": epoch,
                                "operationId": str(uuid4()),
                                "text": text,
                                "expectedTurnId": expected,
                                "inputVersion": state["inputVersion"],
                            }
                            receipt = success(await c.post(path + "/messages", json=payload))
                            assert receipt["state"] == "confirmed", receipt["state"]

                        async with workbench(c, url, data, c.headers["X-RC-Device"]) as stream:
                            await stream.send(
                                json.dumps(
                                    {
                                        "type": "transcript.subscribe",
                                        "subscription": 1,
                                        "scope": {
                                            "target": status["targetId"],
                                            "epoch": epoch,
                                            "threadId": tid,
                                        },
                                    }
                                )
                            )
                            await send("Synthetic first message", None)
                            started = await peer.wait(lambda e: e.get("method") == "turn/started")
                            running = started["params"]["turn"]["id"]
                            await asyncio.wait_for(model.streaming.wait(), 5)
                            await send("Synthetic continuation", running)
                            model.release.set()
                            await peer.wait(lambda e: e.get("method") == "turn/completed")
                            native_users = [
                                e["params"]["item"]
                                for e in peer.events
                                if e.get("method") == "item/completed"
                                and e["params"]["item"]["type"] == "userMessage"
                            ]
                            for message in ["Synthetic first message", "Synthetic continuation"]:
                                assert sum(message in json.dumps(item) for item in native_users) == 1
                            async with asyncio.timeout(5):
                                async for event in stream:
                                    packet = json.loads(event)
                                    if packet["type"] == "transcript.live" and "Offline" in event:
                                        break
                                else:
                                    raise AssertionError("Missing native response")
                            print(
                                "PASS: native turn/start, turn/steer, concurrent terminal events and WSS text"
                            )

                        success(await c.post(target + "/disconnect", json={"connectionEpoch": epoch}))
                        assert tid in (await peer.call("thread/loaded/list", {"limit": 100}))["data"]
    # A subscription can be gone while the thread remains loaded. Exit our
    # private foreground fixture, then read the same disposable history using
    # a new one. RC never restarts or stops a daemon.
    async with (
        offline_provider() as (flags, model),
        private_codex(
            host, flags=flags, standard_socket=True, loopback=os.getenv("RC_FIXTURE_WS") == "1"
        ) as server,
    ):
        async with (
            unix_connect(str(host.path), uri="ws://localhost/", proxy=None) as ws,
            proxy_bridge(host, server, 1),
            host.listen(native=True),
        ):
            peer = Peer(ws)
            await peer.call(
                "initialize",
                {
                    "clientInfo": {"name": "history-reader", "version": "1"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            await ws.send(json.dumps({"method": "initialized"}))

            async def unloaded():
                return tid not in (await peer.call("thread/loaded/list", {"limit": 100}))["data"]

            assert await unloaded()
            profile.write_text(
                f"port={port}\nconfig_dir='history'\nssh_known_hosts='known_hosts'\nssh_direct_only=true\n"
            )
            with start("codex-rc", profile) as initial:
                data = root / "history"
                password = auth_check(url, data, initial)
                async with login(url, data, password) as c:
                    restored = success(await c.post("enroll-ssh", json=host.enrollment(remember=False)))
                    target = "targets/" + restored["targetId"]
                    path = target + "/threads/" + tid
                    history = success(await c.get(target + "/threads"))
                    assert tid not in history["loadedIds"] and any(t["id"] == tid for t in history["threads"])
                    assert await unloaded()
                    resume = {"connectionEpoch": restored["connectionEpoch"], "operationId": str(uuid4())}
                    receipt = success(await c.post(path + "/resume", json=resume))
                    assert receipt["state"] == "confirmed" and receipt["threadId"] == tid
                    assert not await unloaded()
                    assert model.requests == 0
                    print(
                        "PASS: native history is inert until explicit resume, same thread ID and no new turn"
                    )
            finish()


if __name__ == "__main__":
    import socket
    import tempfile
    from pathlib import Path

    assert {name for _, name in socket.if_nameindex()} == {"lo"}, "Requires --network none"
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(exercise(Path(tmp)))
