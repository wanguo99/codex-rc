"""F07-025. Distinguish a fresh device restore from the bounded transport-loss plan."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import secrets
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SOCKET, eventually, login, success, workbench
from test_rust_accounts import rotate
from test_rust_lifecycle import wait_disconnected
from test_rust_manual_stop import settled
from test_rust_restore_triggers import ping
from test_rust_transport_start import Transport


async def missing_after_loss(host, client, base):
    host.case = "unavailable"
    for channel in list(host.channels):
        channel.abort()

    async def retried():
        return len(host.auth) > 1 and not host.channels

    await eventually(retried, seconds=9)
    status = success(await client.get(base + "/status"))
    check(not host.commands and host.paths == [SOCKET, SOCKET], "no probe or start on a default loss")
    check(status["state"] != "online", "failed transport not published")


async def run(root, binary, dist, source):
    host = Transport(root, "rpc")
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)

    def service():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with host.serve(), AsyncExitStack() as stack:
        with service() as (initial, cert, _):
            client = await stack.enter_async_context(login(url, cert.parent, initial))
            await rotate(client, initial, password)
            live = success(await client.post(ENROLL, json=host.enrollment(True)))
            base = "targets/" + live["targetId"]
            check(not host.commands and host.paths == [SOCKET], "initial shared service")
            if source == "loss":
                await missing_after_loss(host, client, base)
                return
        await wait_disconnected(host)
        host.paths.clear()
        host.case = "revoke-probe" if source == "revoke" else "start"
        with service() as (_, cert, _):
            if source == "workspace":
                stream = await stack.enter_async_context(
                    workbench(client, url, cert.parent, client.headers["X-RC-Device"])
                )
                await ping(stream)
            else:
                client = await stack.enter_async_context(login(url, cert.parent, password))
            if source == "revoke":
                try:
                    await asyncio.wait_for(host.paused.wait(), 6)
                    success(await client.post("auth/logout"))
                finally:
                    host.release_command.set()
                await wait_disconnected(host)
                check(host.commands == ["probe"] and host.paths == [SOCKET], "logout stops before command")
            else:
                new = await settled(client, base, "online")
                check(live["connectionEpoch"] != new["connectionEpoch"], "new authenticated epoch")
                check(
                    host.commands == ["probe", "start"] and host.paths == [SOCKET, SOCKET],
                    "one fixed start, then verify",
                )
            check(host.auth == [host.login, host.login] and not host.unexpected, "one authenticated chain")
            check(not host.responses and not host.calls("turn/start"), "no replay")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--source", choices=("login", "workspace", "revoke", "loss"))
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for source in (args.source,) if args.source else ("login", "workspace", "revoke", "loss"):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), source))
                print("PASS", "Rust" if binary else "Python", source, "start authorization", flush=True)
    finish()
