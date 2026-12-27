"""Browser companion to OBS-03. Inject one scan failure into the isolated ASGI service only."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import socket
import tempfile
from time import monotonic
from unittest.mock import patch

import uvicorn

import soak_fixture
from codex_rc.server.config import ServerConfig
from codex_rc.server.web import create_app
from codex_rc.sessions import Conflict
from fixture_tls import certificate

HERE = Path(__file__).resolve().parent


@asynccontextmanager
async def serve(app, listener, cert, key):
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            ssl_certfile=cert,
            ssl_keyfile=key,
            access_log=False,
            log_level="error",
            timeout_graceful_shutdown=5,
        )
    )
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if serving.done():
                    await serving
                    raise RuntimeError("Isolated listener stopped")
                await asyncio.sleep(0.02)
        yield
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, 10)


async def browser(origin, cookie, token, targets, names, runtime, mobile):
    node = await asyncio.create_subprocess_exec(
        "node",
        HERE / "obs03_page.mjs",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )

    async def send(**values):
        node.stdin.write((json.dumps(values) + "\n").encode())
        await node.stdin.drain()

    async def receive(stage):
        line = await asyncio.wait_for(node.stdout.readline(), 55)
        if not line:
            raise RuntimeError(f"Browser stopped before {stage}")
        observed = json.loads(line)
        assert observed["stage"] == stage
        return observed

    try:
        managers = [runtime.active[t].manager for t in targets]
        initial = [m.epoch for m in managers]
        await send(
            origin=origin,
            cookie=cookie,
            token=token,
            targets=targets,
            labels=[names[t] for t in targets],
            epochs=initial,
            mobile=mobile,
        )
        await receive("ready")
        async with asyncio.timeout(60):
            while any(m.scan_lock.locked() or m.scan_health.stale or not m.verified for m in managers):
                await asyncio.sleep(0.05)
        await send(stage="initial")
        await receive("armed")
        manager = managers[1]
        read = manager.history.read_transcript
        rejected = []
        failed_at = None

        async def interrupt_once(scope, *args, **kwargs):
            nonlocal failed_at
            if failed_at is not None:
                return await read(scope, *args, **kwargs)
            assert scope.live and scope.state.id in manager.verified
            failed_at = monotonic()
            manager.scan_failed("timeout")
            assert scope.state.stale_until is not None and scope.state.id not in manager.verified
            try:
                return await read(scope, *args, **kwargs)
            except Conflict:
                rejected.append(scope.state.id)
                raise

        with patch.object(manager.history, "read_transcript", interrupt_once):
            await send(stage="armed")
            after_failure = await receive("rejected")
        assert len(rejected) == 1
        manager.scan_wakeup.set()
        async with asyncio.timeout(70):
            while manager.scan_health.stale or rejected[0] not in manager.verified:
                await asyncio.sleep(0.05)
        assert [m.epoch for m in managers] == initial
        elapsed = round(monotonic() - failed_at, 3)
        await send(stage="verified")
        final = await receive("recovered")
        assert await asyncio.wait_for(node.wait(), 10) == 0
        return dict(rejected=after_failure, restored=final, reverifiedSeconds=elapsed)
    finally:
        if node.returncode is None:
            node.kill()
            await node.wait()


async def probe(threads, frontend, mobile):
    if not (frontend / "dist/index.html").is_file():
        raise ValueError("Build the frontend first")
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
        home = Path(tmp)
        cert, key = certificate(home)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        origin = f"https://127.0.0.1:{port}"
        app = create_app(
            ServerConfig(
                home / "central.sqlite3",
                os.urandom(32),
                frozenset({origin}),
                cert,
                key,
                frontend / "dist",
                port=port,
            )
        )
        cookie = f"__Host-rc-login-{port}"
        runtime = app.state.connections
        with patch.object(soak_fixture, "COOKIE", cookie):
            owners, clients, names, _ = await soak_fixture.synthetic_targets(
                app, origin, 5, threads, 600, 250
            )
        try:
            devices, targets = owners[1]
            async with serve(app, listener, cert, key):
                result = await browser(origin, cookie, devices[0][1], targets, names, runtime, mobile)
            print(json.dumps({"threads": threads, "mobile": mobile, **result}), flush=True)
        finally:
            for client in clients:
                await client.aclose()
            await runtime.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", required=True, type=int, choices=(100, 500))
    parser.add_argument("--frontend", type=Path, default=HERE.parents[1] / "frontend")
    parser.add_argument("--mobile", action="store_true", help="Use 390x844 touch navigation")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled")
    asyncio.run(probe(args.threads, args.frontend.resolve(), args.mobile))
