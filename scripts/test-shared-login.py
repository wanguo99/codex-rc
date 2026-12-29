"""Exercise real HTTPS cookie races on a private ephemeral Codex RC instance."""

import asyncio
from contextlib import asynccontextmanager
import sys
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile

import uvicorn
from codex_rc.server.config import ServerConfig
from codex_rc.server.web import create_app
from codex_rc.passwords import hash_password


def certificate(root):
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
    return cert, key


@asynccontextmanager
async def serve(app, sock, cert, key):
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
        yield
    finally:
        server.should_exit = True
        await task


async def probe(root, web):
    cert, key = certificate(root)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = create_app(
            ServerConfig(
                root / "browser.db",
                os.urandom(32),
                frozenset({f"https://127.0.0.1:{port}"}),
                cert,
                key,
                (web / "dist").resolve(),
                port=port,
            )
        )
        password = secrets.token_urlsafe(24)
        app.state.repository.bootstrap_admin("fixture-admin", hash_password(password))
        app.state.repository.create_user("fixture-member", hash_password(password))
        async with serve(app, sock, cert, key):
            for engine in engines():
                await asyncio.to_thread(
                    subprocess.run,
                    ["node", web / "tests/shared-login-https.mjs", str(port)],
                    env=os.environ | {"RC_FIXTURE_PASSWORD": password, "PLAYWRIGHT_BROWSER": engine},
                    check=True,
                    timeout=90,
                )


def engines():
    return (
        [os.environ["PLAYWRIGHT_BROWSER"]] if "PLAYWRIGHT_BROWSER" in os.environ else ["chromium", "webkit"]
    )


if __name__ == "__main__":
    web = Path(os.environ.get("RC_TEST_FRONTEND", "frontend"))
    if web not in (Path("frontend"), Path("rust-frontend")):
        raise ValueError("Unexpected frontend directory")
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(probe(Path(temp), web))
        if "--terminal" in sys.argv:
            sys.path.insert(0, str(Path("tests").resolve()))
            from terminal_browser import verify

            for engine in engines():
                asyncio.run(verify(engine, serve, Path(temp) / "cert", Path(temp) / "key", web))
