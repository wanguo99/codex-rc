"""F24-106. Verify an empty official App Server over SSH and the CLI proxy."""

import asyncio
from contextlib import closing
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile

from websockets.asyncio.client import unix_connect

from rust_cli import auth_check, free_port, start
from rust_contract import finish
from rust_fixture import ENROLL, Fixture, login, private_codex, success
from rust_native import Peer, offline_provider, proxy_bridge


async def empty(peer):
    for method, params in (
        ("thread/loaded/list", {}),
        (
            "thread/list",
            {
                "currentAccountOnly": True,
                "archived": False,
                "useStateDbOnly": True,
                "sortKey": "recency_at",
                "limit": 1,
            },
        ),
    ):
        result = await peer.call(method, params)
        assert result["data"] == [] and not result.get("nextCursor")


async def exercise(root):
    host = Fixture(root)
    port = free_port()
    profile = root / "config.toml"
    profile.write_text(
        f"port={port}\nconfig_dir='state'\nssh_known_hosts='known_hosts'\nssh_direct_only=true\n"
    )
    data = root / "state"
    url = f"https://127.0.0.1:{port}"
    async with (
        offline_provider() as (flags, model),
        private_codex(host, flags=flags, standard_socket=True) as native,
    ):
        # The terminal takes the real CLI proxy. Rust only sees the authenticated
        # StreamLocal endpoint, with an independently checked host key.
        direct = host.path
        async with (
            proxy_bridge(host, native, 1),
            unix_connect(str(host.path), uri="ws://localhost/", proxy=None) as ws,
        ):
            host.path = direct
            peer = Peer(ws)
            await peer.call(
                "initialize",
                {
                    "clientInfo": {"name": "isolated-catalog", "version": "1"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            await ws.send(json.dumps({"method": "initialized"}))
            await empty(peer)
            async with host.listen(native=True):
                with start("codex-rc", profile) as initial:
                    password = auth_check(url, data, initial)
                    async with login(url, data, password) as client:
                        body = host.enrollment(False)
                        credential = body["credential"]
                        del credential["password"], credential["remember"]
                        credential.update(
                            method="private_key",
                            privateKey=host.client.export_private_key("openssh").decode(),
                        )
                        status = success(await client.post(ENROLL, json=body))
                        base = "targets/" + status["targetId"]
                        live = success(await client.get(base + "/active-threads"))
                        history = success(await client.get(base + "/threads"))
                        for page in (live, history):
                            assert page["loadedIds"] == [] and page["threads"] == []
            await empty(peer)
            assert host.auth and set(host.auth) == {(host.login, "key")}
            assert host.paths and set(host.paths) == {host.expected_path}
            assert model.requests == 0
            with closing(sqlite3.connect((data / "central.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
                assert not db.execute("SELECT 1 FROM central_operations").fetchone()
    finish()
    print("PASS Rust SSH and CLI proxy, empty history and loaded sets, zero operations or turns")


if __name__ == "__main__":
    assert {name for _, name in socket.if_nameindex()} == {"lo"}, "Requires --network none"
    subprocess.run([sys.executable, "-B", "/scripts/verify-isolated-ssh.py"], check=True, timeout=60)
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(asyncio.wait_for(exercise(Path(tmp)), 75))
