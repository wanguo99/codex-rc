"""P1-01. Linux loopback HTTPS, synthetic SSH and in-memory command responses only."""

import argparse
import asyncio
from contextlib import asynccontextmanager, closing
import json
from pathlib import Path
import secrets
import shlex
import sqlite3
import tempfile
import time

import asyncssh
from websockets.asyncio.server import unix_serve
from websockets.frames import OP_PONG

from codex_rc.server.ssh_connector import LINUX_DAEMON_START_COMMAND, LINUX_SOCKET_PROBE_COMMAND
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, SOCKET, eventually, login, success, workbench
from test_rust_accounts import rotate
from test_rust_registration import denied
from test_rust_shared_reads import Host, blocked


class Transport(Host):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        self.paused = asyncio.Event()
        self.release_command = asyncio.Event()
        self.primary = None
        self.began = None
        self.ping = None
        self.methods = {}

    async def command(self, process):
        # Never interpret an SSH command. Compare the whole argument vector
        # against the two literal commands from the reference implementation.
        command = shlex.split(process.command or "")
        if process.get_terminal_type():
            self.unexpected.append("pty")
            process.exit(1)
            return
        if command == ["/usr/bin/id", "-u"]:
            process.stdout.write(f"{self.uid}\n".encode())
            process.exit(0)
            return
        if command == shlex.split(LINUX_SOCKET_PROBE_COMMAND):
            stage = "probe"
        elif command == shlex.split(LINUX_DAEMON_START_COMMAND):
            stage = "start"
        else:
            self.unexpected.append("command")
            process.exit(1)
            return
        self.commands.append(stage)
        if self.case == "revoke-" + stage:
            self.paused.set()
            await self.release_command.wait()
        if stage == "start" and self.case == "unknown":
            # Lost command status cannot prove the daemon did not start.
            process.close()
            return
        if stage == "probe":
            if self.case == "timeout":
                self.began = time.monotonic()
                await process.wait_closed()
                return
            if self.case == "start":
                process.stderr.write(b"x" * 4097)
            output = (SOCKET + "\n").encode()
            if self.case == "oversize":
                output += b"x" * 4097
            process.stdout.write(output)
        process.exit(0)

    @asynccontextmanager
    async def serve(self):
        host = self

        class Endpoint(asyncssh.SSHServer):
            def connection_made(self, conn):
                self.conn = conn
                host.channels.add(conn)
                if host.case == "network":
                    conn.abort()

            def connection_lost(self, exc):
                host.channels.discard(self.conn)

            def password_auth_supported(self):
                return True

            def validate_password(self, username, password):
                host.auth.append(username)
                return username == host.login and password == host.password and host.case != "refused"

            async def delayed(self):
                host.began = time.monotonic()
                await self.conn.wait_closed()
                raise asyncssh.ChannelOpenError(asyncssh.OPEN_CONNECT_FAILED, "fixture")

            def unix_connection_requested(self, path):
                host.paths.append(path)
                if path != SOCKET or host.case == "denied":
                    raise asyncssh.ChannelOpenError(asyncssh.OPEN_ADMINISTRATIVELY_PROHIBITED, host.private)
                if host.case == "history-missing" and len(host.paths) > 1:
                    raise asyncssh.ChannelOpenError(asyncssh.OPEN_CONNECT_FAILED, host.private)
                if host.case not in (
                    "rpc",
                    "heartbeat",
                    "handshake",
                    "init",
                    "history-missing",
                    "history-identity",
                    "retire",
                ) and (len(host.paths) == 1 or host.case == "unavailable"):
                    raise asyncssh.ChannelOpenError(asyncssh.OPEN_CONNECT_FAILED, host.private)
                if host.case == "reopen-timeout":
                    return self.delayed()
                return self.conn.forward_unix_connection(str(host.path))

        def handshake(connection, request):
            if self.case in ("handshake", "reopen-handshake"):
                return connection.respond(403, self.private)

        async with (
            unix_serve(self.handle, path=str(self.path), ping_interval=None, process_request=handshake),
            await asyncssh.create_server(
                Endpoint,
                "127.0.0.1",
                0,
                server_host_keys=[self.key],
                process_factory=self.command,
                config=None,
                encoding=None,
            ) as server,
        ):
            self.port = server.get_port()
            self.write_pin(self.case != "identity")
            try:
                yield
            finally:
                self.release_command.set()
                for connection in list(self.channels):
                    connection.close()

    async def handle(self, ws):
        if self.primary is None:
            self.primary = ws
            self.began = time.monotonic()
            if self.case == "heartbeat":
                send_frame = ws.protocol.send_frame

                def suppress_pong(frame):
                    if frame.opcode is not OP_PONG:
                        send_frame(frame)
                    elif self.ping is None:
                        self.ping = time.monotonic()

                ws.protocol.send_frame = suppress_pong
        await super().handle(ws)

    async def rpc(self, ws, method, params):
        self.methods.setdefault(ws, []).append(method)
        if method == "initialize":
            await super().rpc(ws, method, params)
            if self.case == "init":
                return [self.private]
            return {"userAgent": "fixture/1.2.3 " + self.private, "codexHome": "/fixture/home"}
        result = await super().rpc(ws, method, params)
        if (
            self.case == "history-identity"
            and method == "account/read"
            and ws is not next(iter(self.methods))
        ):
            result["userId"] = "another-account"
        return result


async def enroll(host, client, db):
    job = asyncio.create_task(client.post(ENROLL, json=host.enrollment(host.case == "retire")))
    try:
        if host.case.startswith("revoke-"):
            await asyncio.wait_for(host.paused.wait(), 6)
            success(await client.post("auth/logout"))
            host.release_command.set()
        response = await job
    finally:
        host.release_command.set()
        if not job.done():
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
    check(host.private not in response.text and host.password not in response.text, "private failure")
    check(
        host.auth == ([] if host.case in ("identity", "network") else [host.login]),
        "SSH authentication order",
    )
    check(not host.unexpected, "unexpected request")
    expected = {
        "identity": ([], 0, "主机指纹不匹配"),
        "network": ([], 0, "无法连接 SSH 服务"),
        "refused": ([], 0, "认证失败"),
        "denied": ([], 1, "Socket"),
        "handshake": ([], 1, "握手失败"),
        "init": ([], 1, "初始化失败"),
        "oversize": (["probe"], 1, "Socket"),
        "timeout": (["probe"], 1, "Socket"),
        "revoke-probe": (["probe"], 1, "授权已变化"),
        "revoke-start": (["probe", "start"], 1, "授权已变化"),
        "unavailable": (["probe", "start"], 2, "自动启动"),
        "reopen-timeout": (["probe", "start"], 2, "自动启动"),
        "reopen-handshake": (["probe", "start"], 2, "握手失败"),
    }
    if host.case in expected:
        commands, count, reason = expected[host.case]
        check(
            host.commands == commands and host.paths == [SOCKET] * count,
            (host.case, host.commands, len(host.paths)),
        )
        denied(response, 409)
        check(reason in response.json()["detail"], "wrong failure stage")
        for table in ("targets", "target_passwords", "approved_bindings"):
            check(not db.execute(f"SELECT 1 FROM {table}").fetchone(), "failed enrollment was published")
        if host.case in ("timeout", "reopen-timeout"):
            check(2.7 <= time.monotonic() - host.began < 4.7, "three-second SSH stage deadline")
        return None
    target = success(response)
    check(response.status_code == 201 and target["state"] == "online", "verified enrollment")
    started = host.case in ("start", "unknown")
    check(host.commands == (["probe", "start"] if started else []), "unexpected command")
    check(host.paths == [SOCKET] * (2 if started else 1), "wrong socket or eager history")
    return f"targets/{target['targetId']}"


async def retire(host, client, base):
    status = base + "/status"
    epoch = success(await client.get(status))["connectionEpoch"]
    check(success(await client.get(base + "/credentials"))["savedPassword"], "recovery precondition")
    ready = {
        "method": "account/updated",
        "params": {"reason": "workspaceRoutingReady", "authMode": "chatgptAuthTokens"},
    }
    await host.primary.send(json.dumps(ready))
    check(success(await client.get(base + "/preferences"))["epoch"] == epoch, "routing retired epoch")
    # An outstanding scan cannot defer retirement until the RPC timeout.
    host.block = "thread/loaded/list"
    await host.primary.send(json.dumps({"method": "thread/started", "params": {"thread": host.meta(ACTIVE)}}))
    await host.wait(1)
    # A request with an ID must never be accepted as a passive routing notice.
    await host.primary.send(json.dumps(ready | {"id": 73}))

    async def retired():
        result = success(await client.get(status))
        return result["state"] == "failed" and result["connectionEpoch"] is None and result

    check((await eventually(retired))["errorCode"] == "codex_account_changed", "account transition")
    await asyncio.wait_for(host.primary.wait_closed(), 4)
    host.held.clear()
    for suffix in ("/preferences", "/threads"):
        response = await client.get(base + suffix)
        check(response.is_error and host.private not in response.text, "retired data")
    await asyncio.sleep(3.3)
    check(await retired() and len(host.auth) == 1, "unexpected automatic recovery")
    check(not host.commands and not host.responses and not host.calls("turn/start"), "native action")


async def protocol(host, client, base):
    path = base + "/threads"
    epoch = success(await client.get(base + "/status"))["connectionEpoch"]
    async with blocked(host, "catalog", 2) as read:
        first = read(client, path, {"search": "match"})
        await host.wait(1)
        second = read(client, path, {"search": "different"})
        await host.wait(2)
        ws, raw = host.held[0]
        check(json.loads(raw)["id"] != json.loads(host.held[1][1])["id"], "duplicate call ID")
        for bad in ("{", "[]", '{"id":[]}', '{"method":42}', '{"method":"account/updated","params":[]}'):
            await ws.send(bad)
        await host.release(1)
        check(success(await second)["threads"][0]["id"] == SAVED, "second reply")
        await host.release()
        check(success(await first)["threads"][0]["id"] == ACTIVE, "first reply")
        await ws.send(raw)  # stale duplicate, no waiter
    async with blocked(host, "catalog", 1) as read:
        pending = read(client, path, {"search": "match"})
        await host.wait(1)
        ws, raw = host.held.pop()
        await ws.send(json.dumps({"id": json.loads(raw)["id"], "result": [host.private]}))
        failed = await pending
        check(failed.status_code == 503 and host.private not in failed.text, "invalid result")
    check(not host.history and len(host.paths) == 1, "eager history")
    for ident in (ACTIVE, SAVED):
        response = await client.get(f"{path}/{ident}/transcript")
        page = success(response)
        check(page["turns"][0]["items"][0]["text"] == host.private + ident, "transcript")
    check(len(host.history) == 1 and len(host.channels) == len(host.auth) == 1, "shared SSH")
    check(host.paths == [SOCKET] * 2 and not host.commands, "fixed read-only secondary")
    primary, history = host.methods.values()
    check("thread/items/list" not in primary and history.count("thread/items/list") == 2, "item isolation")
    check(set(history) == {"initialize", "account/read", "thread/items/list"}, "history RPC scope")
    current = success(await client.get(base + "/status"))
    check(current["state"] == "online" and current["connectionEpoch"] == epoch, "primary changed")


async def heartbeat(host, client, base):
    # Continue legitimate notifications while suppressing only the matching
    # native Pong. Unrelated traffic cannot satisfy that liveness deadline.
    async with asyncio.timeout(36):
        while host.ping is None:
            await asyncio.sleep(0.1)
        check(13 <= host.ping - host.began <= 18, "15-second ping")
        while time.monotonic() - host.ping < 12:
            await host.primary.send('{"method":"fixture/notice","params":{}}')
            await asyncio.sleep(1)
        async with blocked(host, "catalog", 1) as read:
            pending = read(client, base + "/threads", {"search": "match"})
            await host.wait(1)
            host.held.clear()
            await host.primary.wait_closed()
            check(13 <= time.monotonic() - host.ping <= 19, "15-second pong deadline")
            check((await asyncio.wait_for(pending, 3)).is_error, "orphaned native waiter")


async def history_rejected(host, client, base):
    epoch = success(await client.get(base + "/status"))["connectionEpoch"]
    rejected = await client.get(f"{base}/threads/{ACTIVE}/transcript")
    check(rejected.status_code == 503 and host.private not in rejected.text, "history unavailable")
    if host.case == "history-identity":
        check("账号" in rejected.json()["detail"], "history account mismatch")
    check(
        host.paths == [SOCKET] * 2 and len(host.auth) == 1 and not host.commands, "secondary caused startup"
    )
    check(not host.calls("thread/items/list"), "history rerouted to primary")
    current = success(await client.get(base + "/status"))
    check(current["state"] == "online" and current["connectionEpoch"] == epoch, "primary interrupted")


async def exercise(binary, dist, case):
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        root = Path(tmp)
        host = Transport(root, case)
        port = free_port()
        async with host.serve():
            service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
            with (
                service as (initial, cert, path),
                closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db,
            ):
                async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as client:
                    await rotate(client, initial, secrets.token_urlsafe(24))
                    base = await enroll(host, client, db)
                    if case == "rpc":
                        await protocol(host, client, base)
                    if case == "heartbeat":
                        await heartbeat(host, client, base)
                    if case == "retire":
                        async with workbench(
                            client, f"https://127.0.0.1:{port}", cert.parent, client.headers["X-RC-Device"]
                        ):
                            await retire(host, client, base)
                    if case.startswith("history-"):
                        await history_rejected(host, client, base)
                    check(not host.unexpected, "unexpected operation")
    print("PASS", "Rust" if binary else "Python", case, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "binary", type=Path, nargs="?", help="Also run the same cases against this Rust executable"
    )
    parser.add_argument("--dist", type=Path, required=True)
    choices = (
        "identity",
        "network",
        "refused",
        "denied",
        "handshake",
        "init",
        "oversize",
        "timeout",
        "revoke-probe",
        "revoke-start",
        "unavailable",
        "reopen-timeout",
        "reopen-handshake",
        "start",
        "unknown",
        "retire",
        "rpc",
        "history-missing",
        "history-identity",
        "heartbeat",
    )
    parser.add_argument("--case", choices=choices, action="append")
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for case in args.case or choices:
            asyncio.run(exercise(binary, args.dist.resolve(strict=True), case))
    finish()
