#!/usr/bin/env python3
"""Isolated HTTPS/WSS delivery probe; never takes a real target or credentials."""

import asyncio
import json
import os
import socket
import ssl
import tempfile
from contextlib import AsyncExitStack, closing
from pathlib import Path

import httpx
import uvicorn
from websockets.asyncio.client import connect

from codex_rc.central.config import CentralConfig
from codex_rc.central.web import create_central_app
from codex_rc.central.tab_sessions import COOKIE_PREFIX, TAB_PREFIX
from codex_rc.monitor import failed_targets
from fixture_tls import certificate
from soak_fixture import central_targets

SLOT = "e" * 32
COOKIE = COOKIE_PREFIX + SLOT
TAB = TAB_PREFIX + SLOT


async def run():
    async with AsyncExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        listener = stack.enter_context(closing(socket.socket()))
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        origin = f"https://127.0.0.1:{listener.getsockname()[1]}"
        cert, key = certificate(root)
        app = create_central_app(
            CentralConfig(root / "central.sqlite3", os.urandom(32), frozenset({origin}), cert, key, root)
        )
        owners, clients, names, wires = await central_targets(app, origin, 2, 1, 30)
        runtime = app.state.connections
        stack.push_async_callback(runtime.close)
        for client in clients:
            stack.push_async_callback(client.aclose)
        devices, targets = owners[0]
        _, token, identity = devices[0]
        target, other = targets
        wire = wires[names[target]]
        dropped = asyncio.Event()
        drop = False

        async def transport(scope, receive, send):
            async def deliver(message):
                if drop and message["type"] == "websocket.send":
                    dropped.set()
                    return
                await send(message)

            await app(scope, receive, deliver)

        server = uvicorn.Server(
            uvicorn.Config(
                transport,
                ssl_certfile=cert,
                ssl_keyfile=key,
                access_log=False,
                log_level="error",
                lifespan="off",
            )
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))

        async def stop():
            server.should_exit = True
            await task

        stack.push_async_callback(stop)
        async with asyncio.timeout(10):
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Fixture server did not start.")
                await asyncio.sleep(0.02)
        ctx = ssl.create_default_context(cafile=str(cert))
        async with httpx.AsyncClient(base_url=origin, verify=ctx, trust_env=False, timeout=3) as http:

            async def ready():
                return (await http.get("/api/v2/health/ready")).status_code == 200

            assert await ready()
            assert (await http.get(TAB + "/diagnostics")).status_code == 401
            # Device-bound event stream in the isolated fixture.
            async with connect(
                origin.replace("https:", "wss:") + TAB + "/events",
                ssl=ctx,
                origin=origin,
                subprotocols=["codex-rc-v2", "device." + identity.device_id],
                additional_headers={"Cookie": f"{COOKIE}={token}"},
                proxy=None,
                open_timeout=3,
            ) as stream:

                async def next_frame():
                    return json.loads(await asyncio.wait_for(stream.recv(), 3))["targets"]

                first = await next_frame()
                assert set(first) == set(targets)
                assert app.state.operational_counts()["eventStreams"] == 1

                # The bound workbench subscribes to loaded threads on both targets.
                # Drain that initial scan before checking single-target invalidation.
                async with asyncio.timeout(8):
                    while True:
                        try:
                            first = await asyncio.wait_for(next_frame(), 0.5)
                            assert set(first) == set(targets)
                        except TimeoutError:
                            break

                # A synthetic native notification, with no native write or approval.
                async def change():
                    await wire.queue.put(json.dumps({"method": "account/rateLimits/updated", "params": {}}))

                await change()
                next_versions = await next_frame()
                assert next_versions[target]["revision"] > first[target]["revision"]
                assert next_versions[other] == first[other]

                # Keep HTTP healthy while the WSS delivery path silently drops a change.
                drop = True
                await change()
                await asyncio.wait_for(dropped.wait(), 3)
                try:
                    await asyncio.wait_for(stream.recv(), 1)
                    raise AssertionError("Dropped event unexpectedly delivered.")
                except TimeoutError:
                    assert await ready()
                    print("PASS: probe detects missing WSS delivery despite HTTP readiness")
                drop = False

                # Failure of one connection does not take the whole workbench offline.
                await wires[names[other]].close()
                async with asyncio.timeout(5):
                    while other in runtime.active:
                        await asyncio.sleep(0.05)
                versions = await next_frame()
                assert set(versions) == {target}
                assert await ready()
                assert failed_targets(runtime.registry.repo.path) == 1
                status = (
                    await http.get(
                        TAB + "/diagnostics",
                        cookies={COOKIE: token},
                        headers={"X-RC-Device": identity.device_id},
                    )
                ).json()
                assert {t["state"] for t in status["targets"]} == {"online", "failed"}
                foreign = owners[1][0][0][0]
                assert all(
                    t["targetId"] not in targets
                    for t in (await foreign.get(TAB + "/diagnostics")).json()["targets"]
                )
                print("PASS: one-target failure, remaining event delivery and owner isolation")
            async with asyncio.timeout(3):
                while app.state.operational_counts()["eventStreams"]:
                    await asyncio.sleep(0.02)
            print("PASS: event stream registration released")


if __name__ == "__main__":
    asyncio.run(run())
