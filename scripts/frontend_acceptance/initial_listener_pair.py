"""Exercise Python's initial-password entry check. No LAN listener or remote service."""

import argparse
import asyncio
import os
from pathlib import Path
import socket
import tempfile

from codex_rc.passwords import initial_password_hash
from codex_rc.server.config import ServerConfig
from codex_rc.server.web import create_app
from fixture_tls import certificate
from obs03_page import serve
from runtime_pair import DIST, probe


async def run(home, touch):
    cert, key = certificate(home)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = listener.getsockname()
        port = address[1]
        app = create_app(
            ServerConfig(
                home / "private.sqlite3",
                os.urandom(32),
                frozenset({f"https://127.0.0.1:{port}"}),
                cert,
                key,
                DIST,
                port=port,
            )
        )
        repo = app.state.repository
        # This documented first-login condition is specific to Python. The Rust
        # startup flow uses a generated secret and has no equivalent predicate.
        name = "admin"
        initial = initial_password_hash(name, name)
        repo.bootstrap_admin(name, initial, must_change_password=True)
        submissions = 0

        async def isolated(scope, receive, send):
            nonlocal submissions
            if (
                scope["type"] == "http"
                and scope["path"] == "/api/v2/auth/password"
                and scope["method"] == "POST"
            ):
                assert scope["server"] == address
                submissions += 1
                if submissions == 1:
                    # Lower trust solely for the first submit. Keep the actual
                    # bound socket, cookies, origin, authentication and reply.
                    await app({**scope, "server": ("127.0.0.2", port)}, receive, send)
                    row = repo.login_record(name)
                    assert row["must_change_password"] and row["password_hash"] == initial
                    return
                assert submissions == 2
            await app(scope, receive, send)

        async with serve(isolated, listener, cert, key):
            await probe("python", port, cert, name, "initial_listener_pair.mjs", narrow=touch)
            row = repo.login_record(name)
            assert submissions == 2 and not row["must_change_password"] and row["password_hash"] != initial


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--touch", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fe-initial-listener-") as directory:
        asyncio.run(run(Path(directory), args.touch))
