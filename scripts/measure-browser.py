#!/usr/bin/env python3
"""Measure real browser rendering through loopback HTTPS/WSS and synthetic native JSON-RPC."""

import argparse
import asyncio
import json
import os
import socket
import tempfile
import time
from contextlib import AsyncExitStack, closing
from pathlib import Path
from uuid import uuid4

import uvicorn
from codex_rc.central.config import CentralConfig
from codex_rc.central.web import COOKIE as CENTRAL_COOKIE, create_central_app
from codex_rc.config import Config
from codex_rc.rpc import AppServer
from codex_rc.sessions import SessionManager, ThreadState
from codex_rc.web import COOKIE as LOCAL_COOKIE, create_app
from fixture_tls import certificate
from soak_fixture import SyntheticWire, central_targets
from soak_metrics import ROOT, build_context, distribution


async def run(args):
    started = time.monotonic()
    samples = {"catalogFirstVisible": [], "approvalVisible": []}
    async with AsyncExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        listener = stack.enter_context(closing(socket.socket()))
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        origin = f"https://127.0.0.1:{listener.getsockname()[1]}"
        cert, key = certificate(root)
        frontend = ROOT / "frontend/dist"
        if not (frontend / "index.html").is_file():
            raise ValueError("Build the frontend first.")
        if args.mode == "central":
            app = create_central_app(
                CentralConfig(
                    root / "central.sqlite3", os.urandom(32), frozenset({origin}), cert, key, frontend
                )
            )
            owners, clients, names, wires = await central_targets(
                app, origin, args.users, args.threads, 3600, args.slow_target_ms
            )
            for client in clients:
                stack.push_async_callback(client.aclose)
            runtime = app.state.connections
            stack.push_async_callback(runtime.close)
            devices, targets = owners[0]
            cookie_name, cookie = CENTRAL_COOKIE, devices[0][1]
            manager = runtime.active[targets[0]].manager
            wire = wires[names[targets[0]]]
        else:
            config = Config(
                root / "fixture.sock",
                str(uuid4()),
                frozenset({origin}),
                cert,
                key,
                frontend,
                session_db=root / "local.sqlite3",
            )
            manager = SessionManager(config.socket)
            app = create_app(config, manager, autostart=False)
            wire = SyntheticWire("synthetic-target-0-0", args.threads)
            manager.rpc = AppServer(wire, manager.event)
            await manager.rpc.connect()
            stack.push_async_callback(manager.rpc.close)
            manager.connected = manager.synchronized = True
            cookie_name, cookie = LOCAL_COOKIE, app.state.auth.login(config.token)
            stack.callback(app.state.auth.close)
        row = wire.rows[0]
        manager.verified.add(row["id"])
        manager.states[row["id"]] = ThreadState(row["id"], row, attached=True)
        manager.changed()
        limited = http_total = 0

        async def observe_http(scope, receive, send):
            async def observed(message):
                nonlocal limited, http_total
                if message["type"] == "http.response.start":
                    http_total += 1
                    limited += int(message["status"] == 429)
                await send(message)

            await app(scope, receive, observed)

        server = uvicorn.Server(
            uvicorn.Config(
                observe_http,
                ssl_certfile=cert,
                ssl_keyfile=key,
                access_log=False,
                log_level="error",
                lifespan="off",
            )
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))

        async def shutdown():
            server.should_exit = True
            await task

        stack.push_async_callback(shutdown)
        async with asyncio.timeout(10):
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Fixture server stopped")
                await asyncio.sleep(0.02)
        child = await asyncio.create_subprocess_exec(
            "node",
            str(ROOT / "frontend/tests/measure-browser.mjs"),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )

        def reply(data):
            child.stdin.write((json.dumps(data) + "\n").encode())

        async def read():
            async with asyncio.timeout(40):
                line = await child.stdout.readline()
            if not line:
                raise RuntimeError("Fixture browser exited before its observation")
            return json.loads(line)

        try:
            reply({"origin": origin, "cookieName": cookie_name, "cookie": cookie, "samples": args.samples})
            for i in range(args.samples):
                assert await read() == {"inject": i}
                tick = time.time_ns() / 1e6
                await wire.queue.put(
                    json.dumps(
                        {
                            "id": i + 1,
                            "method": "item/commandExecution/requestApproval",
                            "params": {
                                "threadId": row["id"],
                                "command": "fixture",
                                "availableDecisions": ["decline"],
                            },
                        }
                    )
                )
                reply({"injectedAt": tick})
                result = await read()
                samples["approvalVisible"].append(result["approvalMs"])
                samples["catalogFirstVisible"].append(result["catalogMs"])
                await wire.queue.put(
                    json.dumps(
                        {
                            "method": "serverRequest/resolved",
                            "params": {"threadId": row["id"], "requestId": i + 1},
                        }
                    )
                )
                reply({})
            assert await child.wait() == 0
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
    report = {
        "observer": "Playwright over loopback HTTPS/WSS",
        "engine": result["engine"],
        "mode": args.mode,
        "build": build_context(),
        "users": args.users if args.mode == "central" else 1,
        "targets": 2 * args.users if args.mode == "central" else 1,
        "threadsPerTarget": args.threads,
        "browserClients": 1,
        "http429": limited,
        "httpResponses": http_total,
        "slowTargetMs": args.slow_target_ms,
        "elapsedSeconds": round(time.monotonic() - started, 3),
        "latency": {k: distribution(v) for k, v in samples.items()},
        "samplesMs": samples,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("local", "central"), required=True)
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--users", type=int, default=1)
    parser.add_argument("--threads", type=int, default=10)
    parser.add_argument("--slow-target-ms", type=int, default=0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not (
        1 <= args.samples <= 100
        and 1 <= args.users <= 5
        and 1 <= args.threads <= 100
        and 0 <= args.slow_target_ms <= 3000
    ):
        parser.error("Invalid fixture dimensions.")
    asyncio.run(run(args))
