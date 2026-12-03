#!/usr/bin/env python3
"""Manual M2 check: a disposable Codex App Server + a loopback SSH fixture.

Does not use the user's CODEX_HOME, agent, SSH keys, credentials, or live daemon.
Only initialization and read-only thread catalog queries are sent; no threads or turns created.
This does not substitute for validation against an authorized real SSH deployment.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import stat
import tempfile
from pathlib import Path

import asyncssh

from codex_rc.central.ssh_connector import ApprovedSSHBinding, KeyAuth, SSHStreamLocalTransport
from codex_rc.rpc import AppServer
from codex_rc.transport import connect_websocket


async def stop(process):
    if process and process.returncode is None:
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 3)
        except TimeoutError:
            process.kill()
            await process.wait()


async def check():
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex binary unavailable")
    with tempfile.TemporaryDirectory(prefix="rc-ssh-poc-") as directory:
        root = Path(directory)
        path = root / "app-server.sock"
        isolated_home = root / "home"
        isolated_home.mkdir(mode=0o700)
        codex_home = isolated_home / ".codex"
        codex_home.mkdir(mode=0o700)
        env = {
            "HOME": str(isolated_home),
            "CODEX_HOME": str(codex_home),
            "XDG_CONFIG_HOME": str(isolated_home / ".config"),
            "XDG_DATA_HOME": str(isolated_home / ".local/share"),
            "XDG_CACHE_HOME": str(isolated_home / ".cache"),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "TMPDIR": str(root),
        }
        host_key = asyncssh.generate_private_key("ssh-ed25519")
        key = asyncssh.generate_private_key("ssh-ed25519")

        class Fixture(asyncssh.SSHServer):
            def begin_auth(self, username):
                return True

            def public_key_auth_supported(self):
                return True

            def validate_public_key(self, username, public):
                return username == "fixture" and public == key.convert_to_public()

            def unix_connection_requested(self, dest_path):
                return (
                    dest_path == str(path)
                    and path.exists()
                    and stat.S_ISSOCK(path.stat().st_mode)
                    and path.stat().st_uid == os.geteuid()
                )

        server = proxy = listener = rpc = native = None
        try:
            server = await asyncio.create_subprocess_exec(
                executable,
                "app-server",
                "--listen",
                "unix://" + str(path),
                env=env,
                cwd=root,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            async with asyncio.timeout(15):
                while not path.exists():
                    if server.returncode is not None:
                        raise RuntimeError("Isolated App Server did not start")
                    await asyncio.sleep(0.05)
            listener = await asyncssh.create_server(
                Fixture,
                "127.0.0.1",
                0,
                server_host_keys=[host_key],
                config=None,
            )
            binding = ApprovedSSHBinding(
                "127.0.0.1", listener.get_port(), "fixture", str(path), host_key.export_public_key().decode()
            )
            rpc = AppServer(SSHStreamLocalTransport(binding, KeyAuth(key)), lambda *_: None)
            await rpc.connect()
            assert (await rpc.call("thread/loaded/list", {}))["data"] == []
            catalog = await rpc.call(
                "thread/list",
                {
                    "currentAccountOnly": True,
                    "archived": False,
                    "useStateDbOnly": True,
                    "sortKey": "recency_at",
                    "limit": 1,
                },
            )
            assert catalog["data"] == []
            # CLI proxy is a byte stream, not the standalone stdio JSON-RPC listener.
            # Feed the WebSocket handshake through the actual CLI subprocess.
            ws_sock, proxy_sock = socket.socketpair()
            try:
                proxy = await asyncio.create_subprocess_exec(
                    executable,
                    "app-server",
                    "proxy",
                    "--sock",
                    str(path),
                    env=env,
                    cwd=root,
                    stdin=proxy_sock,
                    stdout=proxy_sock,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                proxy_sock.close()
                websocket = await connect_websocket(ws_sock)
            except BaseException:
                ws_sock.close()
                proxy_sock.close()
                raise

            class ProxyTransport:
                async def connect(self):
                    return websocket

                async def close(self):
                    await websocket.close()

            native = AppServer(ProxyTransport(), lambda *_: None)
            await native.connect()
            assert (await native.call("thread/loaded/list", {}))["data"] == []
            await rpc.close()
            rpc = None
            assert (await native.call("thread/loaded/list", {}))["data"] == []
            print(
                "PASS: isolated installed Codex App Server, SSH StreamLocal RPC and native CLI proxy; no threads or turns created"
            )
        finally:
            if native:
                await native.close()
            if rpc:
                await rpc.close()
            if listener:
                listener.close()
                await listener.wait_closed()
            await stop(proxy)
            await stop(server)


if __name__ == "__main__":
    asyncio.run(check())
