"""Exercise the native one-file runtime with loopback fixtures and bundled Vue assets."""

import asyncio
import json
import platform
import re
import socket
import sqlite3
import ssl
import sys
from contextlib import AsyncExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory

import asyncssh
import httpx
import uvicorn
from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from codex_rc.central.ssh_connector import (
    WINDOWS_PROXY_COMMAND,
    ApprovedSSHBinding,
    PasswordAuth,
    SSHAppServerTransport,
)
from codex_rc.static_assets import PublicAssets, asset_tree_digest
from fixture_tls import certificate

LOOPBACK = "127.0.0.1"
FIXTURE_USER = "fixture"
FIXTURE_PASSWORD = "synthetic-probe"
FIXTURE_SOCKET = "/fixture/app-server-control.sock"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_database(root):
    with closing(sqlite3.connect(root / "probe.sqlite3")) as db, db:
        db.execute("CREATE TABLE probe (message TEXT NOT NULL)")
        db.execute("INSERT INTO probe VALUES (?)", ("你好",))
    with closing(sqlite3.connect(root / "probe.sqlite3")) as db:
        require(db.execute("SELECT message FROM probe").fetchone() == ("你好",), "SQLite reopen failed")


async def check_browser(root, assets):
    app = FastAPI()
    app.mount("/assets", PublicAssets(directory=assets / "assets"))

    @app.get("/")
    async def index():
        return FileResponse(assets / "index.html")

    @app.websocket("/ws")
    async def echo(websocket: WebSocket):
        await websocket.accept()
        await websocket.send_text(await websocket.receive_text())
        await websocket.close()

    cert, key = certificate(root)
    trust = ssl.create_default_context(cafile=str(cert))
    with socket.socket() as listener:
        listener.bind((LOOPBACK, 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, ssl_certfile=str(cert), ssl_keyfile=str(key), log_level="warning")
        )
        run = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            while not server.started:
                if run.done():
                    run.result()
                    raise RuntimeError("HTTPS fixture failed to start")
                await asyncio.sleep(0.01)
            # The standalone probe uses a clean Vite build without a release
            # manifest. Check its actual dynamic imports across component renames.
            chunks = {
                name
                for entry in (assets / "assets").glob("*.js")
                for name in re.findall(r"""import\(["']\./([\w-]+\.js)["']\)""", entry.read_text("utf-8"))
            }
            require(bool(chunks), "No bundled async assets found")
            async with httpx.AsyncClient(verify=trust, trust_env=False) as client:
                page = (await client.get(f"https://{LOOPBACK}:{port}/")).raise_for_status()
                require(page.content == (assets / "index.html").read_bytes(), "Bundled index mismatch")
                for name in sorted(chunks):
                    asset = (await client.get(f"https://{LOOPBACK}:{port}/assets/{name}")).raise_for_status()
                    require(
                        asset.content == (assets / "assets" / name).read_bytes(),
                        "Bundled async asset mismatch",
                    )
                    require("javascript" in asset.headers["content-type"], "Bundled asset MIME mismatch")
            async with connect(f"wss://{LOOPBACK}:{port}/ws", ssl=trust, proxy=None) as websocket:
                await websocket.send("你好")
                require(await websocket.recv() == "你好", "WSS round trip failed")
        finally:
            server.should_exit = True
            await asyncio.wait_for(run, 10)


async def check_ssh():
    async def native_fixture(websocket):
        message = json.loads(await websocket.recv())
        require(message["method"] == "initialize", "Unexpected native fixture request")
        await websocket.send(json.dumps({"id": message["id"], "result": {"fixture": True}}))
        await websocket.wait_closed()

    async with AsyncExitStack() as stack:
        native = await stack.enter_async_context(serve(native_fixture, LOOPBACK, 0))
        native_port = native.sockets[0].getsockname()[1]
        fixture_connections = set()

        class FixtureSSH(asyncssh.SSHServer):
            def connection_made(self, connection):
                self.connection = connection
                fixture_connections.add(connection)

            def connection_lost(self, exc):
                fixture_connections.discard(self.connection)

            def begin_auth(self, username):
                return True

            def password_auth_supported(self):
                return True

            def validate_password(self, username, password):
                return username == FIXTURE_USER and password == FIXTURE_PASSWORD

            def unix_connection_requested(self, path):
                if path == FIXTURE_SOCKET:
                    return self.connection.forward_connection(LOOPBACK, native_port)
                return False

        async def proxy(process):
            if process.command != WINDOWS_PROXY_COMMAND or process.term_type is not None:
                process.exit(1)
                return
            reader, writer = await asyncio.open_connection(LOOPBACK, native_port)

            async def pipe(source, destination):
                while data := await source.read(65536):
                    destination.write(data)
                    await destination.drain()
                destination.write_eof()

            try:
                await asyncio.gather(pipe(reader, process.stdout), pipe(process.stdin, writer))
            finally:
                writer.close()
                await writer.wait_closed()
                process.exit(0)

        key = asyncssh.generate_private_key("ssh-ed25519")
        ssh = await stack.enter_async_context(
            asyncssh.listen(
                LOOPBACK,
                0,
                server_factory=FixtureSSH,
                server_host_keys=[key],
                config=None,
                gss_host=None,
                process_factory=proxy,
                encoding=None,
            )
        )

        def close_fixture_connections():
            # asyncio's server waits for accepted sockets when closing. The
            # fixture owns these peers and can tear them down after assertions.
            ssh.close()
            for connection in tuple(fixture_connections):
                connection.abort()
            abort_clients = getattr(ssh, "abort_clients", None)
            if abort_clients is not None:
                abort_clients()

        stack.callback(close_fixture_connections)
        public_key = key.export_public_key().decode()
        for binding in (
            ApprovedSSHBinding(LOOPBACK, ssh.get_port(), FIXTURE_USER, FIXTURE_SOCKET, public_key),
            ApprovedSSHBinding.windows_default(LOOPBACK, ssh.get_port(), FIXTURE_USER, public_key),
        ):
            transport = SSHAppServerTransport(binding, PasswordAuth(FIXTURE_PASSWORD))
            try:
                websocket = await transport.connect()
                await websocket.send(json.dumps({"id": 1, "method": "initialize"}))
                require(
                    json.loads(await websocket.recv()) == {"id": 1, "result": {"fixture": True}},
                    "Native SSH handshake failed",
                )
            finally:
                await transport.close()


async def verify(assets):
    with TemporaryDirectory(prefix="codex-rc-probe-中文 ") as temp:
        root = Path(temp)
        check_database(root)
        try:
            await asyncio.wait_for(check_browser(root, assets), 20)
        except TimeoutError as exc:
            raise RuntimeError("Bundled browser/TLS probe timed out.") from exc
        try:
            await asyncio.wait_for(check_ssh(), 23)
        except TimeoutError as exc:
            raise RuntimeError("Bundled SSH transport probe timed out.") from exc


if __name__ == "__main__":
    packed = getattr(sys, "frozen", False)
    require(packed, "Run the native packaged executable")
    bundle = Path(__file__).resolve().parent
    assets = bundle / "web"
    asyncio.run(asyncio.wait_for(verify(assets), 45))
    print(
        json.dumps(
            {
                "system": platform.system(),
                "systemRelease": platform.release(),
                "machine": platform.machine(),
                "python": platform.python_version(),
                "libc": platform.libc_ver(),
                "sqlite": sqlite3.sqlite_version,
                "tls": ssl.OPENSSL_VERSION,
                "frontendSha256": asset_tree_digest(assets),
                "unpackedBytes": sum(item.stat().st_size for item in bundle.rglob("*") if item.is_file()),
                "checks": ["vue", "https", "wss", "sqlite-reopen", "ssh-streamlocal", "ssh-windows-proxy"],
            },
            sort_keys=True,
        )
    )
