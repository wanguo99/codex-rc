"""Official CLI, two clients, one SSH login per epoch and a separate history channel.

Run only via test-rust-native-clients.sh. The historical runner is kept unchanged.
"""

import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import socket
import tempfile
from uuid import uuid4

from websockets.asyncio.client import unix_connect

from rust_cli import auth_check, free_port, start
from rust_contract import finish
from rust_fixture import ENROLL, Fixture, eventually, login, private_codex, success, workbench
from rust_native import Peer, offline_provider, proxy_bridge


@asynccontextmanager
async def server(host, phase, channels):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    profile = host.root / "config.toml"
    data = host.root / phase
    profile.write_text(
        f"port={port}\nconfig_dir='{phase}'\nssh_known_hosts='known_hosts'\nssh_direct_only=true\n"
    )
    async with (
        offline_provider() as (flags, model),
        private_codex(
            host, flags=flags, standard_socket=True, loopback=os.getenv("RC_FIXTURE_WS") == "1"
        ) as native,
        unix_connect(str(host.path), uri="ws://localhost/", proxy=None) as ws,
        proxy_bridge(host, native, channels),
        host.listen(native=True),
    ):
        peer = Peer(ws)
        await peer.call(
            "initialize",
            {
                "clientInfo": {"name": "isolated-terminal", "version": "1"},
                "capabilities": {"experimentalApi": True, "requiredHumanApproval": True},
            },
        )
        await ws.send(json.dumps({"method": "initialized"}))
        with start("codex-rc", profile) as initial:
            password = auth_check(url, data, initial)
            async with login(url, data, password) as client:
                yield client, peer, model, url, data


async def loaded(peer, tid):
    return tid in (await peer.call("thread/loaded/list", {"limit": 100}))["data"]


async def disconnected(host):
    async with asyncio.timeout(3):
        while host.channels:
            await asyncio.sleep(0.03)


async def reconnect(client, host, base, old):
    credential = host.enrollment(False)["credential"]
    response = await client.post(base + "/connect", json=credential)
    assert response.status_code == 202
    admission = success(response)
    assert admission["state"] == "connecting"
    assert admission["operationId"] == credential["operationId"]
    assert admission["connectionEpoch"] and admission["connectionEpoch"] != old

    async def published():
        status = success(await client.get(base + "/status"))
        for field in ("targetId", "operationId", "connectionEpoch", "binding"):
            assert status[field] == admission[field], field
        assert status["state"] in ("connecting", "online") and status["errorCode"] is None
        return status["state"] == "online"

    await eventually(published, 3)
    return admission["connectionEpoch"]


async def replay(host, client, peer, model, base, path, epoch, question):
    async def pending():
        items = success(await client.get(path + "/interactions"))["pending"]
        assert len(items) <= 1
        return items[0] if items else None

    async def answer(item, **fields):
        receipt = success(
            await client.post(
                path + "/interactions/" + item["key"] + "/responses",
                json=dict(
                    connectionEpoch=epoch,
                    operationId=str(uuid4()),
                    contextVersion=item["contextVersion"],
                    **fields,
                ),
            )
        )
        assert receipt["state"] in ("confirmed", "awaiting_confirmation")

    def resolved(request):
        return sum(
            e["method"] == "serverRequest/resolved" and e["params"]["requestId"] == request["id"]
            for e in peer.events
        )

    prompt = await eventually(pending, 3)
    assert prompt["method"] == question["method"]
    await answer(prompt, answers={"color": ["Blue"]})
    method = "item/commandExecution/requestApproval"
    command = await peer.wait(lambda e: e.get("method") in (method, "turn/completed"))
    assert resolved(question) == 1 and command["method"] == method and model.requests == 2
    current = await eventually(pending, 3)
    assert current["method"] == method
    success(await client.post(base + "/disconnect", json={"connectionEpoch": epoch}))
    await disconnected(host)
    assert len(host.auth) == 1 and host.paths == [host.expected_path] * 2
    assert await loaded(peer, command["params"]["threadId"])
    assert resolved(command) == 0
    epoch = await reconnect(client, host, base, epoch)
    snapshot = success(await client.get(base + "/active-threads"))
    assert snapshot["epoch"] == epoch and snapshot["loadedComplete"]
    assert command["params"]["threadId"] in snapshot["loadedIds"]
    again = await eventually(pending, 3)
    assert again["method"] == current["method"] and again["key"] != current["key"]
    assert "cancel" in again["options"] and set(again["options"]) <= {
        d for d in command["params"]["availableDecisions"] if isinstance(d, str)
    }
    await answer(again, choice="cancel")
    await peer.wait(lambda e: e.get("method") == "turn/completed")
    assert resolved(command) == 1 and not await pending()
    print("PASS question and native resolution, same thread, 202 to verified epoch, replay and cancel")
    return epoch


async def conversation(client, peer, model, path, scope, url, data):
    async def send(message, expected):
        state = success(await client.get(path + "/control"))
        assert state["thread"]["activeTurnId"] == expected
        payload = {
            "connectionEpoch": scope["epoch"],
            "operationId": str(uuid4()),
            "text": message,
            "expectedTurnId": expected,
            "inputVersion": state["inputVersion"],
        }
        assert success(await client.post(path + "/messages", json=payload))["state"] == "confirmed"

    async with workbench(client, url, data, client.headers["X-RC-Device"]) as stream:
        await stream.send(json.dumps({"type": "transcript.subscribe", "subscription": 1, "scope": scope}))
        first, second = "Synthetic first message", "Synthetic continuation"
        await send(first, None)
        started = await peer.wait(lambda e: e.get("method") == "turn/started")
        await asyncio.wait_for(model.streaming.wait(), 5)
        await send(second, started["params"]["turn"]["id"])
        model.release.set()
        await peer.wait(lambda e: e.get("method") == "turn/completed")
        for message in (first, second):
            assert (
                sum(
                    event["method"] == "item/completed"
                    and event["params"]["item"]["type"] == "userMessage"
                    and message in json.dumps(event["params"]["item"])
                    for event in peer.events
                )
                == 1
            )
        async with asyncio.timeout(5):
            async for raw in stream:
                if json.loads(raw)["type"] == "transcript.live" and "Offline" in raw:
                    break
            else:
                raise AssertionError("Missing native text")
    print("PASS exactly one native turn/start and steer, concurrent events and WSS text")


async def exercise(root):
    host = Fixture(root)
    cwd = root / "workspace"
    cwd.mkdir()
    # One primary and one lazy history client per verified epoch.
    async with server(host, "current", 4) as (client, peer, model, url, data):
        tid = (await peer.call("thread/start", {"cwd": str(cwd)}))["thread"]["id"]
        turn = await peer.call(
            "turn/start",
            {
                "threadId": tid,
                "input": [{"type": "text", "text": "Fixture only"}],
                "collaborationMode": {"mode": "plan", "settings": {"model": "gpt-5"}},
            },
        )
        question = await peer.wait(
            lambda e: e.get("method") in ("item/tool/requestUserInput", "turn/completed")
        )
        assert question["method"] == "item/tool/requestUserInput"
        assert question["params"]["turnId"] == turn["turn"]["id"] and model.requests == 1
        initial = success(await client.post(ENROLL, json=host.enrollment(False)))
        base = "targets/" + initial["targetId"]
        assert tid in success(await client.get(base + "/active-threads"))["loadedIds"]
        path = base + "/threads/" + tid
        epoch = await replay(host, client, peer, model, base, path, initial["connectionEpoch"], question)
        scope = {"target": initial["targetId"], "epoch": epoch, "threadId": tid}
        await conversation(client, peer, model, path, scope, url, data)
        success(await client.post(base + "/disconnect", json={"connectionEpoch": epoch}))
        await disconnected(host)
        assert len(host.auth) == 2 and host.paths == [host.expected_path] * 4
        assert await loaded(peer, tid)
        assert (await peer.call("thread/read", {"threadId": tid, "includeTurns": False}))["thread"][
            "id"
        ] == tid
        print("PASS SSH released, original client still reads its loaded thread")

    # The idle latest turn now uses the lazy read-only channel, but only
    # after the user's explicit resume. Both channels reuse one SSH login.
    previous = len(host.paths)
    async with server(host, "history", 2) as (client, peer, model, _, _):
        assert not await loaded(peer, tid)
        target = success(await client.post(ENROLL, json=host.enrollment(False)))
        base = "targets/" + target["targetId"]
        history = success(await client.get(base + "/threads"))
        assert tid not in history["loadedIds"] and any(t["id"] == tid for t in history["threads"])
        assert not await loaded(peer, tid)
        assert host.paths[previous:] == [host.expected_path]
        body = {"connectionEpoch": target["connectionEpoch"], "operationId": str(uuid4())}
        receipt = success(await client.post(base + "/threads/" + tid + "/resume", json=body))
        assert receipt["state"] == "confirmed" and receipt["threadId"] == tid
        assert await loaded(peer, tid) and model.requests == 0
        assert len(host.auth) == 3 and host.paths[previous:] == [host.expected_path] * 2
        print("PASS history inert until explicit resume on the original thread, no turn")
    finish()


if __name__ == "__main__":
    assert {name for _, name in socket.if_nameindex()} == {"lo"}, "Requires --network none"
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(exercise(Path(tmp)))
