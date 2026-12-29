"""Preserve the last confirmed checklist across SSH reconnect and a fresh service process.

Only a generated loopback SSH peer, a private database and disposable service
instances are available. No deployment, endpoint or credential options.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from multiprocessing import get_context
import os
from pathlib import Path
import secrets
import socket
import tempfile
from unittest.mock import patch

from codex_rc.passwords import hash_password
from codex_rc.server.config import ServerConfig
from codex_rc.server.trusted_hosts import load_trusted_hosts
from codex_rc.server.vault import initialize_vault_key
from codex_rc.server.web import create_app
from fixture_tls import certificate
from obs03_page import serve
from plan_target import PlanTarget
from runtime_pair import DIST, probe
from runtime_pair_targets import server
from rust_cli import start
from rust_fixture import ENROLL, TURN, eventually, login, success


def worker(pipe, listener, home, signing_key, password, drained):
    async def serve_private():
        port = listener.getsockname()[1]
        cert, key = home / "tls.crt", home / "tls.key"
        app = create_app(
            ServerConfig(
                home / "private.sqlite3",
                signing_key,
                frozenset({f"https://127.0.0.1:{port}"}),
                cert,
                key,
                DIST,
                port=port,
                ssh_hosts=load_trusted_hosts(home / "known_hosts"),
                ssh_direct_only=True,
            )
        )
        initialize_vault_key(app.state.connections.registry, home)
        if password:
            app.state.repository.bootstrap_admin("admin", hash_password(password))
        async with serve(app, listener, cert, key) as server:
            pipe.send("ready")
            assert await asyncio.to_thread(pipe.recv) == "stop"
            # Diagnostic only. Uvicorn can send 1012 while a connection is
            # already closing. Keep that original shutdown path as default.
            if drained:
                # HTTP keep-alive may outlive the page. Only WSS can race
                # the closing handshake when Uvicorn sends its restart code.
                def active_websockets():
                    return any(
                        (getattr(connection, "scope", None) or {}).get("type") == "websocket"
                        for connection in server.server_state.connections
                    )

                async with asyncio.timeout(3):
                    while active_websockets():
                        await asyncio.sleep(0.01)
                assert not active_websockets()

    asyncio.run(serve_private())


@asynccontextmanager
async def python_service(listener, home, signing_key, password, drained):
    ctx = get_context("spawn")
    parent, child = ctx.Pipe()
    service = ctx.Process(target=worker, args=(child, listener, home, signing_key, password, drained))
    service.start()
    child.close()
    try:
        assert await asyncio.to_thread(parent.poll, 20) and parent.recv() == "ready"
        yield
    finally:
        try:
            if service.is_alive():
                parent.send("stop")
            await asyncio.to_thread(service.join, 12)
            if service.is_alive():
                service.terminate()
                await asyncio.to_thread(service.join, 5)
            assert service.exitcode == 0
        finally:
            parent.close()
            service.close()


class Retention(PlanTarget):
    sequence = ("confirmed", "reconnect", "restart")

    async def advance(self, step):
        if step == "confirmed":
            await self.emit(
                "turn/plan/updated",
                turnId=TURN,
                plan=[
                    {"step": "confirmed first", "status": "completed"},
                    {"step": "confirmed second", "status": "inProgress"},
                ],
            )
            return
        if step == "reconnect":
            self.after = len(self.frames)
            self.running = False
            self.loaded.clear()
        await self.change(step)

    def verify(self):
        self.verify_reads()
        assert not self.loaded and len(self.auth) == 3
        assert not any(f.get("method") == "thread/resume" for f in self.frames[self.after :])
        assert not self.calls("thread/goal/get")
        assert len(self.epochs) == 3 and len(set(self.epochs)) == 3 and all(self.epochs)


async def run(home, binary, narrow, drained=False):
    async with Retention(home / "alpha").listen() as host, AsyncExitStack() as stack:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        service = await stack.enter_async_context(AsyncExitStack())
        if binary:
            port, root, password = await service.enter_async_context(server(home, pin, binary))
        else:
            listener = stack.enter_context(socket.socket())
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            root = home
            certificate(home)
            signing_key = os.urandom(32)
            password = secrets.token_urlsafe(24)
            await service.enter_async_context(python_service(listener, home, signing_key, password, drained))
        url = f"https://127.0.0.1:{port}"
        client = await stack.enter_async_context(login(url, root, password))
        record = success(await client.post(ENROLL, json={**host.enrollment(), "label": host.account}))
        assert record["state"] == "online" and record["connectionEpoch"]
        path = "targets/" + record["targetId"]
        host.epochs = [record["connectionEpoch"]]

        async def change(step):
            nonlocal client
            if step == "reconnect":
                status = success(
                    await client.post(path + "/disconnect", json={"connectionEpoch": host.epochs[-1]})
                )
                assert status["state"] == "offline" and status["manuallyDisconnected"]
                success(await client.post(path + "/connect", json=host.enrollment()["credential"]))
            else:
                assert step == "restart"
                await client.aclose()
                await service.aclose()
                if binary:
                    with patch.dict(os.environ, {"HOME": str(home), "PATH": os.environ["PATH"]}, clear=True):
                        initial = stack.enter_context(start(binary, home / "fixture.toml"))
                    assert not initial
                else:
                    await stack.enter_async_context(
                        python_service(listener, home, signing_key, None, drained)
                    )
                client = await stack.enter_async_context(login(url, root, password))

            async def online():
                status = success(await client.get(path + "/status"))
                return status["connectionEpoch"] if status["state"] == "online" else None

            epoch = await eventually(online, 6)
            assert epoch and epoch not in host.epochs
            host.epochs.append(epoch)

        host.change = change
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "fe11_retention_pair.mjs",
            narrow=narrow,
        )
        host.verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--case", choices=["drained"])
    args = parser.parse_args()
    if args.case and args.rust_binary:
        parser.error("The independent shutdown control is for Uvicorn only")
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe11-store-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow, args.case == "drained"))
