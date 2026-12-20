"""Exercise real HTTPS cookie races on a private ephemeral Central instance."""

import asyncio
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile

import uvicorn
from codex_rc.central.config import CentralConfig
from codex_rc.central.web import create_central_app
from codex_rc.passwords import hash_password


async def probe(root):
    cert, key = root / "cert", root / "key"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            key,
            "-out",
            cert,
            "-days",
            "1",
        ],
        check=True,
        capture_output=True,
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = create_central_app(
            CentralConfig(
                root / "browser.db",
                os.urandom(32),
                frozenset({f"https://127.0.0.1:{port}"}),
                cert,
                key,
                Path("frontend/dist").resolve(),
                port=port,
            )
        )
        password = secrets.token_urlsafe(24)
        app.state.repository.bootstrap_admin("fixture-admin", hash_password(password))
        server = uvicorn.Server(
            uvicorn.Config(app, ssl_certfile=cert, ssl_keyfile=key, log_level="warning", access_log=False)
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Test service did not start")
                await asyncio.sleep(0.05)
            for engine in ("chromium", "webkit"):
                await asyncio.to_thread(
                    subprocess.run,
                    ["node", "frontend/tests/shared-login-https.mjs", str(port)],
                    env=os.environ | {"RC_FIXTURE_PASSWORD": password, "PLAYWRIGHT_BROWSER": engine},
                    check=True,
                    timeout=90,
                )
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(probe(Path(temp)))
