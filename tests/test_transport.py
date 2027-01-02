"""Actual loopback SSH handshake + synthetic App Server, never a real CLI account."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from time import monotonic, time
from uuid import uuid4
from urllib.parse import quote

import httpx
from browser_client import AsyncBrowserClient, login_cookie
from unittest.mock import patch, Mock

import asyncssh
from websockets.asyncio.server import unix_serve
from websockets.exceptions import ConnectionClosed

from codex_rc.server.config import ServerConfig
from codex_rc.server.web import create_app
from codex_rc.server.vault import initialize_vault_key
from codex_rc.server.ssh_connector import (
    ApprovedSSHBinding,
    KeyAuth,
    LINUX_DAEMON_START_COMMAND,
    LINUX_DEFAULT_SOCKET_SUFFIX,
    LINUX_SOCKET_PROBE_COMMAND,
    PasswordAuth,
    SSHAppServerTransport,
    WINDOWS_DAEMON_START_COMMAND,
    WINDOWS_DAEMON_VERSION_COMMAND,
    WINDOWS_PROXY_COMMAND,
    WINDOWS_SOCKET_PROBE_COMMAND,
    WINDOWS_VERSION_COMMAND,
)
from codex_rc.rpc import AppServer
from codex_rc.domain import ThreadState
from codex_rc.transport import TransportFailure
from unix_transport_fixture import LocalUnixTransport
from test_sessions import APPROVAL, T, metadata

PASSWORD = "synthetic-ssh-fixture-only"
ORIGIN = "https://localhost:6202"


class TransportTests(unittest.IsolatedAsyncioTestCase):
    history_text = None

    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "app-server.sock"
        self.clients = set()
        self.ssh_clients = set()
        self.authentications = []
        self.opened = []
        self.proxy_commands = []
        self.service_identity = (0, b"12345\n")
        self.proxy_available = True
        self.windows_probe_results = {}
        self.windows_start_works = False
        self.linux_start_fixture = False
        self.linux_started = False
        self.linux_default = "/home/fixture" + LINUX_DEFAULT_SOCKET_SUFFIX
        self.requests = []
        self.output_bytes = []
        self.command_output = ""
        self.project_cwd = metadata(T)["cwd"]
        self.directory_checks = []
        self.started_threads = []
        self.file_root = Path(self.tmp.name) / "sftp"
        self.file_root.mkdir()
        self.hold_socket: asyncio.Event | None = None
        self.host_key = asyncssh.generate_private_key("ssh-ed25519")
        self.client_key = asyncssh.generate_private_key("ssh-ed25519")
        fixture = self

        class IsolatedSSH(asyncssh.SSHServer):
            def connection_made(self, conn):
                self.conn = conn
                fixture.ssh_clients.add(conn)

            def connection_lost(self, exc):
                fixture.ssh_clients.discard(self.conn)

            def begin_auth(self, username):
                return True

            def password_auth_supported(self):
                return True

            def public_key_auth_supported(self):
                return True

            def validate_password(self, username, password):
                fixture.authentications.append((username, "password"))
                return username == "fixture" and password == PASSWORD

            def validate_public_key(self, username, key):
                fixture.authentications.append((username, "key"))
                return username == "fixture" and key == fixture.client_key.convert_to_public()

            def unix_connection_requested(self, dest_path):
                fixture.opened.append(dest_path)
                if fixture.linux_start_fixture and dest_path == fixture.linux_default:
                    if not fixture.linux_started:
                        raise asyncssh.ChannelOpenError(asyncssh.OPEN_CONNECT_FAILED, "fixture absent")
                    return self.conn.forward_unix_connection(str(fixture.path))
                if dest_path != str(fixture.path):
                    return False
                if fixture.hold_socket is not None:

                    async def hold():
                        await fixture.hold_socket.wait()
                        raise asyncssh.ChannelOpenError(asyncssh.OPEN_CONNECT_FAILED, "fixture cancelled")

                    return hold()
                return True

        self.daemon = await unix_serve(self.handle, path=str(self.path))
        self.ssh = await asyncssh.create_server(
            IsolatedSSH,
            "127.0.0.1",
            0,
            server_host_keys=[self.host_key],
            config=None,
            process_factory=self.run_proxy,
            sftp_factory=lambda channel: asyncssh.SFTPServer(channel, chroot=os.fsencode(self.file_root)),
            encoding=None,
        )
        self.binding = ApprovedSSHBinding(
            "127.0.0.1",
            self.ssh.get_port(),
            "fixture",
            str(self.path),
            self.host_key.export_public_key().decode(),
        )
        self.transports = []
        self.tasks = []

    async def asyncTearDown(self):
        if self.hold_socket is not None:
            self.hold_socket.set()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        for transport in self.transports:
            await transport.close()
        for client in list(self.ssh_clients):
            client.abort()
        await asyncio.gather(*(conn.wait_closed() for conn in list(self.ssh_clients)))
        self.ssh.close()
        await self.ssh.wait_closed()
        self.daemon.close()
        await self.daemon.wait_closed()
        self.tmp.cleanup()

    async def until(self, predicate):
        async with asyncio.timeout(5):
            while not predicate():
                await asyncio.sleep(0.01)

    def transport(self, credential=None, binding=None, *, authorize_start=None):
        result = SSHAppServerTransport(
            binding or self.binding, credential or PasswordAuth(PASSWORD), authorize_start=authorize_start
        )
        self.transports.append(result)
        return result

    async def run_proxy(self, process):
        if process.term_type == "xterm-256color":
            try:
                while True:
                    try:
                        raw = await process.stdin.read(4096)
                    except asyncssh.TerminalSizeChanged:
                        continue
                    if not raw:
                        break
                    process.stdout.write(raw)
            finally:
                process.exit(0)
            return
        self.proxy_commands.append(process.command)
        if process.command == "/usr/bin/id -u":
            status, output = self.service_identity
            process.stdout.write(output)
            process.exit(status)
            return
        if self.linux_start_fixture and process.command == LINUX_SOCKET_PROBE_COMMAND:
            process.stdout.write((self.linux_default + "\n").encode())
            process.exit(0)
            return
        if self.linux_start_fixture and process.command == LINUX_DAEMON_START_COMMAND:
            self.linux_started = True
            process.exit(0)
            return
        if self.windows_start_works and process.command == WINDOWS_DAEMON_START_COMMAND:
            self.proxy_available = True
            process.stdout.write(b'{"status":"started"}\r\n')
            process.exit(0)
            return
        if reply := self.windows_probe_results.get(process.command):
            status, output = reply
            process.stdout.write(output)
            process.exit(status)
            return
        if (
            not self.proxy_available
            or process.command != "cmd.exe /d /c codex app-server proxy"
            or process.term_type is not None
        ):
            process.exit(1)
            return
        remote, writer = await asyncio.open_unix_connection(self.path)

        async def copy(source, destination):
            while data := await source.read(65536):
                destination.write(data)
                await destination.drain()
            destination.write_eof()

        try:
            await asyncio.gather(copy(process.stdin, writer), copy(remote, process.stdout))
        finally:
            writer.close()
            await writer.wait_closed()
            process.exit(0)

    async def handle(self, ws):
        self.clients.add(ws)
        try:
            async for raw in ws:
                msg = json.loads(raw)
                method, params = msg.get("method"), msg.get("params", {})
                if "id" not in msg:
                    continue
                self.requests.append(method)
                result = {}
                if method == "thread/loaded/list":
                    result = {"data": [T]}
                elif method == "account/read":
                    self.assertFalse(params["refreshToken"])
                    result = {
                        "account": {"type": "chatgpt"},
                        "userId": "synthetic-native-user",
                        "workspaceRouting": {"chatgptAccountId": "synthetic-account"},
                    }
                elif method == "thread/list":
                    result = {
                        "data": [
                            dict(metadata(i), cwd=self.project_cwd)
                            for i in params.get("includedThreadIds", [])
                        ]
                    }
                elif method == "thread/read":
                    result = {"thread": dict(metadata(T), cwd=self.project_cwd)}
                elif method == "thread/turns/list":
                    turn = {"id": "turn", "status": "completed", "itemsView": "notLoaded", "items": []}
                    result = {"data": [turn] if self.history_text else [], "nextCursor": None}
                elif method == "thread/items/list":
                    self.assertEqual(params["threadId"], T)
                    self.assertEqual(params["turnId"], "turn")
                    item = {"id": "reply", "type": "agentMessage", "text": self.history_text}
                    result = {
                        "data": [{"turnId": "turn", "item": item}] if self.history_text else [],
                        "nextCursor": None,
                    }
                elif method == "thread/items/read":
                    self.assertEqual(params, {"threadId": T, "turnId": "turn", "itemIds": ["cmd"]})
                    item = {"id": "cmd", "type": "commandExecution", "aggregatedOutput": self.command_output}
                    result = {"data": [{"turnId": "turn", "item": item}]}
                    payload = json.dumps({"id": msg["id"], "result": result}, ensure_ascii=False)
                    self.output_bytes.append(len(payload.encode()))
                    await ws.send(payload)
                    continue
                elif method == "fs/getMetadata":
                    # The synthetic daemon trusts the path. RC must independently
                    # recheck the SSH directory before forwarding a selection.
                    self.directory_checks.append(params["path"])
                    result = {"isDirectory": True, "isFile": False, "isSymlink": False}
                elif method == "thread/start":
                    self.started_threads.append(params)
                    result = {"thread": dict(metadata(str(uuid4())), cwd=params["cwd"])}
                elif method == "thread/resume":
                    result = {
                        "thread": dict(metadata(T), cwd=self.project_cwd),
                        "initialTurnsPage": {"data": []},
                    }
                    await ws.send(
                        json.dumps(
                            {
                                "id": 42,
                                "method": APPROVAL,
                                "params": {
                                    "threadId": T,
                                    "availableDecisions": ["accept", "decline"],
                                    "command": "fixture",
                                },
                            }
                        )
                    )
                await ws.send(json.dumps({"id": msg["id"], "result": result}))
        except ConnectionClosed:
            pass  # Expected when the isolated SSH channel is abruptly lost.
        finally:
            self.clients.discard(ws)

    async def ssh_environment(
        self, binding=None, *, terminal=False, browser_origin=None, web=Path("frontend")
    ):
        root = Path(self.tmp.name)
        config = ServerConfig(root / "central.db", os.urandom(32), frozenset({ORIGIN}), root, root, root)
        if binding and binding.windows:
            config = replace(
                config,
                ssh_direct_only=True,
                ssh_hosts={
                    ("192.0.2.10", 22): asyncssh.generate_private_key("ssh-ed25519")
                    .export_public_key()
                    .decode()
                },
                windows_ssh_hosts={(binding.address, binding.port): binding.host_public_key},
            )
        if browser_origin:
            config = replace(
                config, origins=config.origins | {browser_origin}, frontend=(web / "dist").resolve()
            )
        app = create_app(replace(config, ssh_terminal_enabled=terminal))
        connections = app.state.connections
        self.addAsyncCleanup(connections.close)
        repo = app.state.repository
        registry = connections.registry
        user = repo.bootstrap_admin("fixture-owner", "hash")
        token = "fixture-owner-cookie"
        repo.issue(user["id"], "hash", app.state.auth.digest(token), time() + 3600)
        owner = app.state.auth.identity(token)
        approval = registry.approve(user["id"], "fixture", binding or self.binding)
        client = AsyncBrowserClient(
            transport=httpx.ASGITransport(app=app),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
            cookies={login_cookie(app): token},
        )
        self.addAsyncCleanup(client.aclose)
        target = registry.claim(owner, approval)
        self.assertEqual(self.authentications, [])
        return client, connections, owner, approval, target

    async def connect_sftp_target(self, client, connections, owner, target):
        body = dict(method="password", operationId=str(uuid4()), password=PASSWORD)
        response = await client.post(f"/api/v2/targets/{target}/connect", json=body)
        self.assertEqual(response.status_code, 202, response.text)
        await self.until(lambda: connections.active[target].online)
        entry = connections.reader(owner, target)
        self.tasks.append(entry.task)
        return entry

    async def test_notification_events_are_scoped_and_never_replay_operations(self):
        client, connections, owner, approval, target = await self.ssh_environment()
        entry = await self.connect_sftp_target(client, connections, owner, target)
        service = client._transport.app.state.notifications
        path = "/api/v2/notifications"
        response = await client.put(path, json={"barkKey": "notification-fixture"})
        self.assertEqual(response.status_code, 200, response.text)
        manager = entry.manager
        manager.states[T] = ThreadState(T, metadata(T), attached=True)
        manager.verified.add(T)
        calls = []

        def post(url, headers, body):
            self.assertEqual(url, "https://api.day.app/push")
            calls.append(json.loads(body))
            return 200

        with patch("codex_rc.server.notifications.post", post):

            def event(method, params, **extra):
                manager.event(
                    dict(method=method, params=dict(threadId=T, **params), **extra), manager.last_seq + 1
                )

            for i, method in enumerate(
                ["item/commandExecution/requestApproval", "item/tool/requestUserInput"]
            ):
                for _ in range(2):
                    event(method, dict(command="private-fixture"), id=i)
            for status in ("completed", "failed", "interrupted"):
                event("turn/completed", dict(turn=dict(id=str(uuid4()), status=status, items=[])))
            self.assertEqual(service.queue.qsize(), 4)
            while not service.queue.empty():
                await service.deliver(*service.queue.get_nowait())
            self.assertEqual(
                [c["body"] for c in calls],
                ["有工具或操作等待审批", "有问题等待回答", "任务已完成", "任务执行异常"],
            )
            self.assertNotIn("private-fixture", str(calls))
            self.assertNotIn(T, str(calls))
            link = path + "/open/" + calls[0]["url"].split("#notice=")[1]
            self.assertEqual((await client.get(link)).json(), dict(target=target, thread=T))
            event("item/commandExecution/requestApproval", {}, id=5)
            event("serverRequest/resolved", dict(requestId=5))
            await service.deliver(*service.queue.get_nowait())
            self.assertEqual(len(calls), 4)
            service.visibility("tab", owner, True)
            event("turn/completed", dict(turn=dict(id=str(uuid4()), status="completed", items=[])))
            await service.deliver(*service.queue.get_nowait())
            self.assertEqual(len(calls), 4)
            service.visibility("tab", owner, False)
            event("turn/completed", dict(turn=dict(id=str(uuid4()), status="completed", items=[])))
            await service.deliver(*service.queue.get_nowait())
            self.assertEqual(len(calls), 5)
            connections.registry.revoke(approval)
            self.assertEqual((await client.get(link)).status_code, 404)
        self.assertNotIn("turn/start", self.requests)

    async def test_terminal_separate_pty_ownership_and_shutdown(self):
        client, connections, owner, approval, target = await self.ssh_environment(terminal=True)
        initialize_vault_key(connections.registry, Path(self.tmp.name))
        response = await client.post(
            f"/api/v2/targets/{target}/connect",
            json=dict(method="password", operationId=str(uuid4()), password=PASSWORD, remember=True),
        )
        self.assertEqual(response.status_code, 202)
        await self.until(lambda: connections.active[target].online)
        entry = connections.reader(owner, target)
        self.tasks.append(entry.task)
        app = client._transport.app
        epoch = entry.manager.epoch
        data = dict(
            type="open",
            targetId=target,
            threadId=T,
            epoch=epoch,
            pageId=str(uuid4()),
            cols=80,
            rows=24,
            defaultDirectory=True,
        )

        async def open_ws(body, origin=ORIGIN, device=owner.device_id):
            incoming, outgoing = asyncio.Queue(), asyncio.Queue()
            scope = {
                "type": "websocket",
                "scheme": "wss",
                "path": "/api/v2/terminal",
                "query_string": b"",
                "headers": [
                    (b"host", client.base_url.netloc),
                    (b"origin", origin.encode()),
                    (b"cookie", f"{login_cookie(app)}=fixture-owner-cookie".encode()),
                ],
                "subprotocols": ["codex-rc-terminal-v1", "device." + device],
            }
            await incoming.put({"type": "websocket.connect"})
            await incoming.put({"type": "websocket.receive", "text": json.dumps(body)})
            task = asyncio.create_task(app(scope, incoming.get, outgoing.put))
            self.addAsyncCleanup(self.stop_terminal, task)

            async def receive():
                message = await asyncio.wait_for(outgoing.get(), 4)
                if message["type"] == "websocket.accept":
                    return await receive()
                if "text" in message:
                    return json.loads(message["text"])
                return message

            return incoming, receive, task

        with (
            patch.object(connections.registry, "resolve", side_effect=PermissionError),
            patch.object(entry.manager, "read_scope") as read_scope,
        ):
            _, receive, task = await open_ws(data)
            await asyncio.wait_for(task, 3)
            self.assertEqual((await receive())["code"], "changed")
            read_scope.assert_not_called()
        self.assertEqual(len(self.authentications), 1)
        for body, opts in [
            (data, {"device": "wrong"}),
            (data, {"origin": "https://other.invalid"}),
            (dict(data, epoch="expired"), {}),
            (dict(data, targetId=str(uuid4())), {}),
            (dict(data, command="untrusted"), {}),
        ]:
            _, receive, task = await open_ws(body, **opts)
            await asyncio.wait_for(task, 3)
            self.assertIn((await receive())["type"], ["websocket.close", "error"])
        self.assertEqual(len(self.authentications), 1)
        # A verified RC-created thread need not be in thread/list yet.
        fresh = str(uuid4())
        entry.manager.states[fresh] = ThreadState(fresh, metadata(fresh), attached=True)
        entry.manager.verified.add(fresh)
        entry.manager.created_here.add(fresh)
        self.assertTrue(entry.manager.current_created(fresh))
        # The separately authenticated PTY must verify the service UID as well.
        self.enterContext(
            patch.object(
                connections.registry,
                "transport_binding",
                side_effect=lambda binding: replace(binding, service_uid=12345),
            )
        )
        queue, receive, task = await open_ws(dict(data, threadId=fresh))
        self.assertEqual((await receive())["type"], "ready")
        self.assertEqual(self.proxy_commands, ["/usr/bin/id -u"])
        self.assertEqual(len(self.authentications), 2)
        _, other, duplicate = await open_ws(data)
        self.assertEqual((await other())["type"], "error")
        await duplicate
        await queue.put(
            {"type": "websocket.receive", "text": json.dumps(dict(type="resize", cols=100, rows=32))}
        )
        await queue.put({"type": "websocket.receive", "bytes": b"fixture\x03"})
        self.assertEqual((await receive())["bytes"], b"fixture\x03")
        await queue.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(task, 3)
        self.assertIs(connections.reader(owner, target), entry)
        self.assertEqual(entry.manager.epoch, epoch)
        await self.until(lambda: len(self.ssh_clients) == 1)
        live_ssh = set(self.ssh_clients)
        # A list refresh is a one-shot, read-only request on the independent
        # authenticated terminal transport. It must never fall through to open.
        probe = dict(type="inspect", targetId=target, threadId=fresh, epoch=epoch, pageId=str(uuid4()))
        count = len(self.authentications)
        for forbidden in [dict(slot=2), dict(command="untrusted"), dict(cols=80, rows=24)]:
            _, receive, task = await open_ws(dict(probe, **forbidden))
            await asyncio.wait_for(task, 3)
            self.assertEqual((await receive())["code"], "frame")
        self.assertEqual(len(self.authentications), count)
        with (
            patch("codex_rc.server.terminal.start_pty") as create,
            patch("codex_rc.server.terminal_status.discover", return_value={2: "a" * 32}) as discover,
            patch("codex_rc.server.terminal_mux.Managed.status", return_value="active") as foreground,
            patch("codex_rc.server.terminal_mux.Managed.end") as end,
        ):
            _, receive, task = await open_ws(probe)
            observed = await receive()
            await asyncio.wait_for(task, 3)
            self.assertEqual(observed["type"], "inventory")
            self.assertEqual(len(observed["slots"]), 1)
            slot = observed["slots"][0]
            self.assertEqual(slot["slot"], 2)
            self.assertEqual(slot["state"], "active")
            self.assertGreater(slot["confirmedAt"], 0)
            self.assertEqual(len(self.authentications), count + 1)
            # Both projections reuse one batched personal lookup and no new terminal SSH.
            for path in ("active-threads", "threads"):
                page = await client.get(f"/api/v2/targets/{target}/{path}")
                self.assertEqual(page.status_code, 200)
                captured = {row["id"]: row.get("terminalSlots") for row in page.json()["threads"]}
                self.assertEqual(captured.get(fresh), [slot])
                self.assertIsNone(captured.get(T))
            self.assertEqual(len(self.authentications), count + 1)
            discover.assert_awaited_once()
            foreground.assert_awaited_once()
            create.assert_not_awaited()
            end.assert_not_awaited()
        await self.until(lambda: self.ssh_clients == live_ssh)
        # An abrupt mobile WSS close detaches only the terminal's SSH client.
        # A new client may reattach the exact instance, never a replacement.
        observed_pane = Mock()

        async def pending_output(*_):
            await asyncio.Event().wait()

        observed_pane.stdout.read = pending_output
        with (
            patch("codex_rc.server.terminal.discover", return_value={2: "a" * 32, 3: "b" * 32}),
            patch("codex_rc.server.terminal.start_pty", return_value=(observed_pane, None, None)) as create,
            patch("codex_rc.server.terminal_mux.Managed.status", return_value="active"),
            patch("codex_rc.server.terminal_mux.Managed.end") as end,
        ):
            resume = dict(data, threadId=fresh, slot=2, instance=slot["instance"])
            for _ in range(2):
                incoming, receive, task = await open_ws(dict(resume, pageId=str(uuid4())))
                ready = await receive()
                self.assertTrue(ready["resumed"])
                self.assertEqual(ready["instances"], {"2": "a" * 32, "3": "b" * 32})
                self.assertEqual((await receive())["type"], "status")
                await incoming.put({"type": "websocket.disconnect", "code": 1006})
                await asyncio.wait_for(task, 3)
                await self.until(lambda: self.ssh_clients == live_ssh)
            _, receive, task = await open_ws(dict(resume, instance="c" * 32))
            self.assertEqual((await receive())["code"], "slot")
            await asyncio.wait_for(task, 3)
            self.assertEqual(create.await_count, 2)
            observed_pane.stdin.write.assert_not_called()
            end.assert_not_awaited()
            self.assertIs(connections.reader(owner, target), entry)
        _, receive, task = await open_ws(data)
        self.assertEqual((await receive())["type"], "ready")
        connections.registry.revoke(approval)
        await asyncio.wait_for(task, 4)
        self.assertNotIn("thread/resume", self.requests)
        self.assertNotIn("turn/start", self.requests)

    @staticmethod
    async def stop_terminal(task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def test_history_output_concurrent_offsets_and_fresh_reread(self):
        from codex_rc.domain import MAX_TEXT

        client, connections, owner, approval, target = await self.ssh_environment()
        await self.connect_sftp_target(client, connections, owner, target)
        path = f"/api/v2/targets/{target}/threads/{T}/items/cmd"

        async def read(offset):
            return await client.get(path, params={"turnId": "turn", "field": "output", "offset": offset})

        self.command_output = "甲" * MAX_TEXT + "旧尾部"
        first, second = await asyncio.gather(read(0), read(MAX_TEXT))
        self.assertEqual(first.json()["text"], "甲" * MAX_TEXT)
        self.assertEqual(second.json()["text"], "旧尾部")
        self.command_output = "甲" * MAX_TEXT + "新尾部🙂"
        self.assertEqual((await read(MAX_TEXT)).json()["text"], "新尾部🙂")
        self.assertEqual(len(self.output_bytes), 3)
        connections.registry.revoke(approval)
        denied = await asyncio.gather(read(0), read(MAX_TEXT))
        self.assertEqual([response.status_code for response in denied], [404, 404])
        self.assertEqual(self.requests.count("thread/items/read"), 3)
        self.assertNotIn("thread/resume", self.requests)

    async def test_history_output_budget_across_ssh_and_revocation(self):
        from codex_rc.domain import MAX_TEXT

        client, connections, owner, approval, target = await self.ssh_environment()
        await self.connect_sftp_target(client, connections, owner, target)
        path = f"/api/v2/targets/{target}/threads/{T}/items/cmd"
        self.command_output = "示例🙂x" * (MAX_TEXT + 1)
        params = {"turnId": "turn", "field": "output"}
        sizes = []
        start = monotonic()
        for offset in range(0, len(self.command_output), MAX_TEXT):
            response = await client.get(path, params={**params, "offset": offset})
            self.assertEqual(response.status_code, 200, response.text[:100])
            page = response.json()
            sizes.append(len(response.content))
            self.assertEqual(page["text"], self.command_output[offset : offset + MAX_TEXT])
            end = offset + len(page["text"])
            self.assertEqual(page["nextOffset"], end if end < len(self.command_output) else None)
        elapsed = monotonic() - start
        self.assertEqual(len(sizes), 5)
        self.assertEqual(len(self.output_bytes), len(sizes))
        self.assertGreater(sum(self.output_bytes), 4 * sum(sizes))
        connections.registry.revoke(approval)
        denied = await client.get(path, params={**params, "offset": MAX_TEXT})
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(self.requests.count("thread/items/read"), len(sizes))
        self.assertNotIn("thread/resume", self.requests)
        if os.environ.get("CODEX_RC_REPORT_HISTORY_BUDGET") == "1":
            print(
                dict(
                    pages=len(sizes),
                    native_json=sum(self.output_bytes),
                    http_bytes=sum(sizes),
                    elapsed_ms=round(elapsed * 1000, 2),
                )
            )

    async def test_sftp_browse_and_create_once_in_unused_empty_directory(self):
        project = self.file_root / "projects"
        empty = project / "空 项目"
        empty.mkdir(parents=True)
        for name in (".git", ".ssh", ".codex", ".codex-rc"):
            (project / name).mkdir()
        (project / "file.txt").write_text("fixture")
        (project / "linked").symlink_to(empty.name, target_is_directory=True)
        client, connections, owner, _, target = await self.ssh_environment()
        base = f"/api/v2/targets/{target}"
        entry = await self.connect_sftp_target(client, connections, owner, target)
        epoch = entry.manager.epoch

        async def browse(**fields):
            response = await client.post(base + "/directory-tree", json={"connectionEpoch": epoch, **fields})
            self.assertEqual(response.status_code, 200, response.text)
            page = response.json()
            self.assertEqual((page["targetId"], page["epoch"]), (target, epoch))
            self.assertIsNone(page["nextCursor"])
            return page

        root = await browse()
        self.assertEqual(root["cwd"], "/")
        self.assertIsNone(root["selectionToken"])
        self.assertEqual([item["name"] for item in root["items"]], ["projects"])
        parent = await browse(directory=root["items"][0]["token"])
        self.assertEqual([item["name"] for item in parent["items"]], [empty.name])
        leaf = await browse(directory=parent["items"][0]["token"])
        cwd = "/projects/" + empty.name
        self.assertEqual(leaf["cwd"], cwd)
        self.assertTrue(leaf["selectionToken"])
        self.assertEqual(leaf["items"], [])
        crumbs = leaf["breadcrumbs"]
        self.assertEqual([item["name"] for item in crumbs], ["/", "projects", empty.name])
        self.assertEqual((await browse(directory=crumbs[1]["token"]))["cwd"], "/projects")
        self.assertNotIn(cwd, (await client.get(base + "/directories")).json()["paths"])
        self.assertFalse(self.started_threads)
        self.assertNotIn("thread/resume", self.requests)

        body = {"connectionEpoch": epoch, "operationId": str(uuid4()), "cwd": cwd}
        self.assertEqual((await client.post(base + "/threads", json=body)).json()["state"], "rejected")
        self.assertFalse(self.directory_checks)
        body.update(operationId=str(uuid4()), directoryToken=leaf["selectionToken"])
        created = (await client.post(base + "/threads", json=body)).json()
        self.assertEqual(created["state"], "confirmed", created)
        self.assertIn(created["threadId"], entry.manager.created_here)
        self.assertEqual((await client.post(base + "/threads", json=body)).json(), created)
        self.assertEqual(self.directory_checks, [cwd])
        self.assertEqual(self.started_threads, [{"cwd": cwd}])
        self.assertNotIn("turn/start", self.requests)
        self.assertEqual(self.authentications, [("fixture", "password")])
        self.assertFalse(self.proxy_commands)
        self.assertEqual(list(empty.iterdir()), [])

    async def test_mkdir_is_exclusive_scoped_and_does_not_start_a_session(self):
        project = self.file_root / "project"
        project.mkdir()
        client, connections, owner, _, target = await self.ssh_environment()
        base = f"/api/v2/targets/{target}"
        entry = await self.connect_sftp_target(client, connections, owner, target)
        epoch = entry.manager.epoch
        root = (await client.post(base + "/directory-tree", json={"connectionEpoch": epoch})).json()
        body = dict(connectionEpoch=epoch, parent=root["items"][0]["token"], name="新 项目")

        async def mkdir(**fields):
            return await client.post(base + "/directories", json={**body, **fields})

        for name in ("..", " ", "a/b", "a\b", ".SSH", ".git", ".codex", "x" * 256, "中" * 90):
            self.assertIn((await mkdir(name=name)).status_code, (409, 422))
        for fields in (
            {"parent": "/project"},
            {"parent": root["breadcrumbs"][0]["token"]},
            {"connectionEpoch": "stale"},
        ):
            self.assertEqual((await mkdir(**fields)).status_code, 409)
        self.assertEqual(list(project.iterdir()), [])
        result = await mkdir()
        self.assertEqual(result.status_code, 201, result.text)
        page = result.json()
        self.assertEqual(page["cwd"], "/project/新 项目")
        self.assertTrue(page["selectionToken"])
        self.assertTrue((project / "新 项目").is_dir())
        self.assertEqual((await mkdir()).status_code, 409)
        self.assertFalse(self.started_threads)
        project.rename(self.file_root / "other")
        project.symlink_to("other", target_is_directory=True)
        self.assertEqual((await mkdir(name="outside")).status_code, 409)
        self.assertFalse((project / "outside").exists())

    async def test_sftp_directory_tokens_recheck_scope_and_reject_replaced_directory(self):
        project = self.file_root / "project"
        project.mkdir()
        client, connections, owner, _, target = await self.ssh_environment()
        base = f"/api/v2/targets/{target}"
        tree = base + "/directory-tree"
        entry = await self.connect_sftp_target(client, connections, owner, target)
        epoch = entry.manager.epoch
        root = (await client.post(tree, json={"connectionEpoch": epoch})).json()
        directory = root["items"][0]["token"]
        request = {"connectionEpoch": epoch, "directory": directory}
        wrong_device = await client.post(tree, json=request, headers={"X-RC-Device": "another-device"})
        self.assertEqual(wrong_device.status_code, 401)
        raw_path = await client.post(tree, json={**request, "directory": "/project"})
        self.assertEqual(raw_path.status_code, 409)
        selected = (await client.post(tree, json=request)).json()

        async def reject_create(cwd, token):
            body = {
                "connectionEpoch": epoch,
                "operationId": str(uuid4()),
                "cwd": cwd,
                "directoryToken": token,
            }
            response = await client.post(base + "/threads", json=body)
            self.assertEqual(response.json()["state"], "rejected", response.text)

        token = selected["selectionToken"]
        await reject_create("/project", directory)
        await reject_create("/other", token)
        project.rename(self.file_root / "other")
        project.symlink_to("other", target_is_directory=True)
        self.assertEqual((await client.post(tree, json=request)).status_code, 409)
        await reject_create("/project", token)
        project.unlink()
        (self.file_root / "other").rename(project)
        self.assertEqual((await client.post(base + "/disconnect")).status_code, 200)
        entry = await self.connect_sftp_target(client, connections, owner, target)
        epoch = entry.manager.epoch
        self.assertNotEqual(request["connectionEpoch"], epoch)
        self.assertEqual((await client.post(tree, json=request)).status_code, 409)
        request["connectionEpoch"] = epoch
        self.assertEqual((await client.post(tree, json=request)).status_code, 409)
        await reject_create("/project", token)
        self.assertFalse(self.started_threads)
        self.assertNotIn("turn/start", self.requests)

    async def test_project_file_upload_streams_through_the_verified_ssh_connection(self):
        self.project_cwd = "/project"
        project = self.file_root / "project"
        project.mkdir()
        (self.file_root / "outside").mkdir()
        (project / "existing.bin").symlink_to("../outside/protected.bin")
        (self.file_root / "outside" / "protected.bin").write_bytes(b"protected")
        client, connections, owner, _, target = await self.ssh_environment()
        target_path = f"/api/v2/targets/{target}"
        entry = await self.connect_sftp_target(client, connections, owner, target)
        await entry.manager.scan()
        path = target_path + f"/threads/{T}/project-files"
        epoch = {"connectionEpoch": entry.manager.epoch}
        control = target_path + f"/threads/{T}/control"
        version = (await client.get(control)).json()["projectDirectoryVersion"]
        self.assertRegex(version, "^[0-9a-f]{64}$")
        headers = {
            "Content-Type": "application/octet-stream",
            "X-RC-Device": owner.device_id,
            "X-RC-Project-Directory-Version": version,
        }

        async def upload(name, data, **extra):
            return await client.post(
                path,
                params=extra.pop("params", epoch),
                headers={**headers, "X-RC-File-Name": quote(name, safe=""), **extra},
                content=data,
            )

        for name in ("../escape.bin", "..\\escape.bin", ".ssh", "CON.zip", "file:alt.zip"):
            self.assertEqual((await upload(name, b"fixture")).status_code, 422)
        invalid = await upload("test.bin", b"fixture", **{"X-RC-Device": "another-device"})
        self.assertEqual(invalid.status_code, 401)
        invalid = await upload("test.bin", b"fixture", params={"connectionEpoch": "stale"})
        self.assertEqual(invalid.status_code, 409)
        self.assertEqual(invalid.json()["code"], "STALE_SCOPE")
        oversized = await upload("test.bin", b"", **{"Content-Length": str(1024**3 + 1)})
        self.assertEqual(oversized.status_code, 413)
        self.assertEqual((await upload("existing.bin", b"forbidden")).status_code, 409)
        self.assertEqual((self.file_root / "outside" / "protected.bin").read_bytes(), b"protected")

        payload = bytes(range(256)) * 16_384

        async def chunks():
            for offset in range(0, len(payload), 64 * 1024):
                yield payload[offset : offset + 64 * 1024]

        async def cancelled_chunks():
            yield b"partial data"
            await asyncio.Future()

        canceled = asyncio.create_task(
            upload("canceled.bin", cancelled_chunks(), **{"Content-Length": "200"})
        )
        await self.until(lambda: bool(list(project.glob(".codex-rc-upload-*"))))
        canceled.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await canceled
        await self.until(lambda: not list(project.glob(".codex-rc-upload-*")))
        self.assertFalse((project / "canceled.bin").exists())

        name = "合成大文件.zip"
        incomplete = await upload("incomplete.bin", chunks(), **{"Content-Length": str(len(payload) + 1)})
        self.assertEqual(incomplete.status_code, 400, incomplete.text)
        result = await upload(name, chunks(), **{"Content-Length": str(len(payload))})
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(
            result.json(), {"name": name, "size": len(payload), "projectDirectoryVersion": version}
        )
        self.assertEqual((project / name).read_bytes(), payload)
        self.assertEqual((await upload(name, b"replacement")).status_code, 409)
        self.assertEqual((project / name).read_bytes(), payload)
        self.assertFalse(list(project.glob(".codex-rc-upload-*")))
        self.assertFalse((project / "incomplete.bin").exists())

        (self.file_root / "linked").symlink_to("outside", target_is_directory=True)
        self.project_cwd = "/linked"
        entry.manager.states[T].metadata["cwd"] = "/linked"
        headers["X-RC-Project-Directory-Version"] = (await client.get(control)).json()[
            "projectDirectoryVersion"
        ]
        rejected = await upload("escaped.bin", b"fixture")
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertFalse((self.file_root / "outside" / "escaped.bin").exists())
        self.assertEqual(self.authentications, [("fixture", "password")])
        self.assertNotIn("turn/start", self.requests)

    async def test_project_upload_binds_selection_before_stream_and_publication(self):
        self.project_cwd = "/first"
        first, other = [self.file_root / name for name in ("first", "other")]
        first.mkdir()
        other.mkdir()
        client, connections, owner, _, target = await self.ssh_environment()
        entry = await self.connect_sftp_target(client, connections, owner, target)
        await entry.manager.scan()
        base = f"/api/v2/targets/{target}/threads/{T}"
        header = "X-RC-Project-Directory-Version"

        async def control():
            response = await client.get(base + "/control")
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["projectDirectoryVersion"]

        async def upload(versions, data=b"abc", name="file.bin"):
            headers = httpx.Headers(
                {"Content-Type": "application/octet-stream", "X-RC-File-Name": name, "Content-Length": "3"}
            )
            headers.update([(header, version) for version in versions])
            return await client.post(
                base + "/project-files",
                params={"connectionEpoch": entry.manager.epoch},
                headers=headers,
                content=data,
            )

        def rejected(r):
            self.assertEqual(r.status_code, 409, r.text)
            self.assertEqual(r.json()["code"], "PROJECT_DIRECTORY_CHANGED")
            self.assertNotIn("/other", r.text)
            self.assertFalse(list(other.iterdir()))

        selected = await control()
        self.assertRegex(selected, "^[0-9a-f]{64}$")
        self.assertEqual(await control(), selected)
        for versions in ([], ["bad"], ["a" * 65], [selected, selected]):
            r = await upload(versions)
            self.assertEqual(r.status_code, 422, r.text)
            self.assertEqual(r.json()["code"], "PROJECT_DIRECTORY_VERSION_REQUIRED")
        rejected(await upload(["0" * 64]))

        # No scan has delivered the new native directory to the control projection yet.
        self.project_cwd = "/other"
        with patch.object(entry.rpc.transport, "open_project_sftp") as opened:
            rejected(await upload([selected]))
            opened.assert_not_called()
        self.project_cwd = "/first"
        rejected(await upload([selected]))
        selected = await control()
        self.project_cwd = "/other"
        await entry.manager.scan()
        self.assertNotEqual(await control(), selected)
        rejected(await upload([selected]))
        self.project_cwd = "/first"
        await entry.manager.scan()
        rejected(await upload([selected]))  # Moving away and back retires the old choice.
        self.assertFalse(list(first.iterdir()))
        selected = await control()

        async def moving_body():
            yield b"a"
            self.assertTrue(list(first.glob(".codex-rc-upload-*.part")))
            self.project_cwd = "/other"
            yield b"bc"

        rejected(await upload([selected], moving_body()))
        self.assertFalse(list(first.iterdir()))
        self.project_cwd = "/first"
        rejected(await upload([selected]))
        await entry.manager.scan()
        selected = await control()
        saved = await upload([selected])
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(saved.json()["projectDirectoryVersion"], selected)
        self.project_cwd = "/other"
        await entry.manager.scan()
        rejected(await upload([selected], name="next.bin"))
        self.assertEqual(list(first.iterdir()), [first / "file.bin"])
        self.assertEqual((first / "file.bin").read_bytes(), b"abc")
        fresh = await control()
        self.assertNotEqual(fresh, selected)
        with connections.registry.repo.db(write=True) as db:
            db.execute("UPDATE targets SET config_revision=config_revision+1 WHERE id=?", (target,))
        self.assertNotEqual(await control(), fresh)
        rejected(await upload([fresh]))
        self.assertNotIn("turn/start", self.requests)

    async def test_owner_api_connect_duplicate_disconnect_and_key(self):
        client, connections, owner, _, target = await self.ssh_environment()
        path = "/api/v2/targets/" + target
        body = dict(method="password", operationId=str(uuid4()), password=PASSWORD)
        self.assertEqual((await client.get(path + "/status")).json()["state"], "offline")
        for _ in range(2):
            self.assertEqual((await client.post(path + "/connect", json=body)).status_code, 202)
        await self.until(lambda: connections.active[target].online)
        self.assertEqual((await client.get(path + "/status")).json()["state"], "online")
        self.assertEqual(self.requests, ["initialize", "thread/list"])
        self.assertEqual(len(self.authentications), 1)
        await client.post(path + "/disconnect")
        self.assertFalse(connections.active)
        status = (await client.post(path + "/connect", json=body)).json()
        self.assertIsNotNone(status["lastVerifiedAt"])
        self.assertEqual(status["state"], "offline")
        self.assertEqual(len(self.authentications), 1)
        self.assertEqual((await client.post(path + "/credentials")).status_code, 503)
        initialize_vault_key(connections.registry, Path(self.tmp.name))
        info = (await client.post(path + "/credentials")).json()
        self.assertTrue(info["hasPrivateKey"])
        self.assertNotIn("PRIVATE", str(info))
        self.assertEqual((await client.post(path + "/credentials")).status_code, 409)
        self.client_key = asyncssh.import_public_key(info["publicKey"])
        response = await client.post(
            path + "/connect",
            json=dict(method="dedicated", revision=info["revision"], operationId=str(uuid4())),
        )
        self.assertEqual(response.status_code, 202)
        await self.until(lambda: connections.active[target].online)
        self.assertEqual((await client.delete(path)).status_code, 200)
        self.assertFalse(connections.active)
        self.assertEqual((await client.get(path + "/status")).status_code, 404)
        self.assertEqual((await client.get("/api/v2/targets")).json()["items"], [])
        self.assertNotIn(PASSWORD.encode(), connections.registry.repo.path.read_bytes())

    async def test_verified_ssh_survives_idle_and_other_valid_owner_device(self):
        client, connections, owner, _, target = await self.ssh_environment()
        path = "/api/v2/targets/" + target
        body = dict(method="password", operationId=str(uuid4()), password=PASSWORD)
        self.assertEqual((await client.post(path + "/connect", json=body)).status_code, 202)
        await self.until(lambda: connections.active[target].online)
        original = connections.active[target]
        # Advance only the runtime's inactivity clock, not the Web expiry
        # clock or SSH server. No HTTP heartbeat is needed to maintain SSH.
        with patch("codex_rc.server.runtime.monotonic", return_value=monotonic() + 3600):
            await asyncio.sleep(1.1)
            self.assertIs(connections.active.get(target), original)
            self.assertEqual((await client.get(path + "/status")).json()["state"], "online")
        repo = connections.registry.repo
        repo.issue(owner.user_id, "hash", "fixture-second-device-digest", time() + 3600)
        second = repo.identity("fixture-second-device-digest")
        repo.revoke(owner.user_id, owner.device_id)
        await asyncio.sleep(1.1)
        self.assertIs(connections.reader(second, target), original)
        self.assertEqual(len(self.authentications), 1)
        repo.revoke(second.user_id, second.device_id)
        await self.until(lambda: target not in connections.active)
        self.assertEqual(len(self.authentications), 1)
        self.assertFalse(connections.recovering)

    async def test_explicit_reconnect_uses_only_verified_saved_credentials_without_recent_web_password(self):
        client, connections, owner, _, target = await self.ssh_environment()
        repo = connections.registry.repo
        root = Path(self.tmp.name)
        initialize_vault_key(connections.registry, root)
        path = "/api/v2/targets/" + target
        reconnect = {"operationId": str(uuid4())}
        missing = await client.post(path + "/reconnect", json=reconnect)
        self.assertEqual(
            (missing.status_code, missing.json()["code"]), (409, "SAVED_SSH_CREDENTIALS_UNAVAILABLE")
        )
        self.assertEqual(self.authentications, [])
        connected = await client.post(
            path + "/connect",
            json=dict(method="password", operationId=str(uuid4()), password=PASSWORD, remember=True),
        )
        self.assertEqual(connected.status_code, 202)
        await self.until(lambda: connections.active[target].online)
        original = (await client.get(path + "/status")).json()["connectionEpoch"]
        self.assertEqual(original, connections.active[target].manager.epoch)
        self.assertEqual((await client.post(path + "/disconnect")).json()["state"], "offline")
        with repo.db(write=True) as db:
            db.execute(
                "UPDATE web_sessions SET issued_at=? WHERE device_id=?", (time() - 1800, owner.device_id)
            )
        with repo.db() as db, self.assertRaises(PermissionError):
            connections.registry.require_active(db, owner)
        for _ in range(2):
            response = await client.post(path + "/reconnect", json=reconnect)
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(response.json()["operationId"], reconnect["operationId"])
        await self.until(lambda: connections.active[target].online)
        self.assertEqual(len(self.authentications), 2)
        current = connections.active[target]
        stale = await client.post(path + "/disconnect", json={"connectionEpoch": original})
        self.assertEqual(stale.status_code, 409)
        self.assertIs(connections.active[target], current)
        self.assertTrue(current.online)
        status = (await client.get(path + "/status")).json()
        self.assertEqual(status["operationId"], reconnect["operationId"])
        self.assertNotEqual(original, status["connectionEpoch"])
        stopped = await client.post(path + "/disconnect", json={"connectionEpoch": status["connectionEpoch"]})
        self.assertEqual(stopped.json()["state"], "offline")
        self.assertEqual((await client.post(path + "/reconnect", json=reconnect)).json()["state"], "offline")
        self.assertEqual(len(self.authentications), 2)

    async def test_verified_ssh_loss_reconnects_once_with_saved_credential_and_new_epoch(self):
        client, connections, owner, _, target = await self.ssh_environment()
        initialize_vault_key(connections.registry, Path(self.tmp.name))
        path = "/api/v2/targets/" + target
        body = dict(method="password", operationId=str(uuid4()), password=PASSWORD, remember=True)
        self.assertEqual((await client.post(path + "/connect", json=body)).status_code, 202)
        await self.until(lambda: connections.active[target].online)
        original = connections.active[target]
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.05, 0.2)):
            for conn in list(self.ssh_clients):
                conn.abort()
            await self.until(
                lambda: (
                    target in connections.active
                    and connections.active[target] is not original
                    and connections.active[target].online
                )
            )
        replacement = connections.reader(owner, target)
        self.assertNotEqual(original.manager.epoch, replacement.manager.epoch)
        self.assertEqual(len(self.authentications), 2)
        self.assertEqual(self.requests, ["initialize", "thread/list"] * 2)
        await client.post(path + "/disconnect")
        self.assertFalse(connections.active)
        self.assertFalse(connections.recovering)

    async def test_environment_rename_revision_and_public_metadata(self):
        client, connections, _, _, target = await self.ssh_environment()
        path = "/api/v2/targets/" + target
        update = {"expectedRevision": 1, "label": "new name"}
        renamed = await client.patch(path, json=update)
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["configRevision"], 2)
        self.assertEqual((await client.patch(path, json=update)).status_code, 409)
        self.assertEqual((await client.get(path)).json()["label"], "new name")
        initialize_vault_key(connections.registry, Path(self.tmp.name))
        payload = dict(method="public_only", publicKey=self.client_key.export_public_key().decode())
        info = await client.post(path + "/credentials", json=payload)
        self.assertEqual(info.status_code, 201)
        self.assertFalse(info.json()["hasPrivateKey"])
        response = await client.post(
            path + "/connect", json=dict(method="dedicated", operationId=str(uuid4()), revision=1)
        )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(self.authentications)

    async def test_staged_key_rotation_promotes_only_after_verified_catalog(self):
        client, connections, owner, _, target = await self.ssh_environment()
        path = "/api/v2/targets/" + target
        initialize_vault_key(connections.registry, Path(self.tmp.name))
        old = (await client.post(path + "/credentials")).json()

        async def stage():
            return (
                await client.post(path + "/credentials/rotate", json={"expectedRevision": old["revision"]})
            ).json()

        first = await stage()
        self.assertEqual(first, await stage())
        await client.delete(path + "/credentials/candidates/" + first["id"])
        candidate = await stage()
        self.assertNotEqual(candidate["id"], first["id"])

        async def verify():
            return await client.post(
                path + "/connect",
                json=dict(
                    method="candidate",
                    candidateId=candidate["id"],
                    revision=candidate["revision"],
                    operationId=str(uuid4()),
                ),
            )

        self.assertEqual((await verify()).status_code, 202)
        await self.until(lambda: not connections.active)
        status = (await client.get(path + "/credentials")).json()
        self.assertEqual(status["active"], old)
        self.assertEqual(status["candidate"], candidate)
        self.client_key = asyncssh.import_public_key(candidate["publicKey"])
        self.assertEqual((await verify()).status_code, 202)
        await self.until(lambda: target in connections.active and connections.active[target].online)
        status = (await client.get(path + "/credentials")).json()
        self.assertIsNone(status["candidate"])
        self.assertEqual(status["active"]["publicKey"], candidate["publicKey"])
        self.assertEqual(status["active"]["revision"], 2)
        self.assertEqual(
            (await client.post(path + "/credentials/rotate", json={"expectedRevision": 1})).status_code, 409
        )
        await client.post(path + "/disconnect")

    async def test_owner_api_wrong_password_and_revocation_during_channel_open(self):
        client, connections, owner, approval, target = await self.ssh_environment()
        path = "/api/v2/targets/" + target
        await client.post(
            path + "/connect", json=dict(method="password", operationId=str(uuid4()), password="incorrect")
        )
        await self.until(lambda: not connections.active)
        self.assertEqual((await client.get(path + "/status")).json()["errorCode"], "ssh_authentication")
        self.assertEqual(len(self.authentications), 1)
        self.hold_socket = asyncio.Event()
        await client.post(
            path + "/connect", json=dict(method="password", operationId=str(uuid4()), password=PASSWORD)
        )
        await self.until(lambda: bool(self.opened))
        connections.registry.revoke(approval)
        await self.until(lambda: not connections.active)
        self.assertEqual((await client.get(path + "/status")).status_code, 404)
        self.assertEqual(self.requests, [])

    async def test_owner_api_host_mismatch_and_revoked_device(self):
        binding = replace(
            self.binding,
            host_public_key=asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )
        client, connections, owner, _, target = await self.ssh_environment(binding)
        path = "/api/v2/targets/" + target
        body = dict(method="password", operationId=str(uuid4()), password=PASSWORD)
        await client.post(path + "/connect", json=body)
        await self.until(lambda: not connections.active)
        self.assertEqual((await client.get(path + "/status")).json()["errorCode"], "ssh_host_identity")
        self.assertFalse(self.authentications)
        repo = connections.registry.repo
        # Use the fixture owner's active device revocation to test stale cookies.
        repo.revoke(owner.user_id, owner.device_id)
        self.assertEqual((await client.post(path + "/connect", json=body)).status_code, 401)
        self.assertEqual((await client.get(path + "/credentials")).status_code, 401)
        self.assertFalse(self.authentications)

    async def test_local_close_when_peer_drops_before_close_reply(self):
        transport = self.transport()
        rpc = AppServer(transport, lambda *_: None)
        await rpc.connect()
        pending = asyncio.get_running_loop().create_future()
        rpc.waiters["fixture"] = pending
        close = transport.close

        async def close_without_reply():
            # The proxy can tear down its channel without a WebSocket close frame.
            next(iter(self.clients)).transport.abort()
            await self.until(lambda: rpc.reader.done())
            await close()

        with patch.object(transport, "close", close_without_reply):
            with self.assertNoLogs("codex_rc.rpc", level="WARNING"):
                await rpc.close()
        with self.assertRaises(ConnectionResetError):
            await pending
        self.assertTrue(rpc.closed.is_set())
        self.assertIsNone(rpc.reader)
        await self.until(lambda: not self.ssh_clients and not self.clients)

    async def test_unexpected_peer_loss_still_warns(self):
        rpc = AppServer(self.transport(), lambda *_: None)
        await rpc.connect()
        with self.assertLogs("codex_rc.rpc", level="WARNING") as logs:
            next(iter(self.clients)).transport.abort()
            await asyncio.wait_for(rpc.closed.wait(), 3)
        self.assertIn("App Server connection ended (ConnectionClosedError)", logs.output[0])
        await rpc.close()

    async def test_pinned_password_and_key_authenticated_read(self):
        for credential in (PasswordAuth(PASSWORD), KeyAuth(self.client_key)):
            transport = self.transport(credential)
            rpc = AppServer(transport, lambda *_: None)
            await rpc.connect()
            self.assertEqual(await rpc.call("thread/loaded/list", {}), {"data": [T]})
            await rpc.close()
            await self.until(lambda: not self.ssh_clients and not self.clients)
            self.assertIsNone(transport._credential)
            self.assertFalse(transport._pumps)
        self.assertEqual(set(self.authentications), {("fixture", "password"), ("fixture", "key")})
        self.assertEqual(self.opened, [str(self.path)] * 2)
        self.assertFalse(self.proxy_commands)
        self.assertNotIn(PASSWORD, repr(PasswordAuth(PASSWORD)))

    async def test_service_uid_is_verified_after_authentication_before_streamlocal(self):
        binding = replace(self.binding, service_uid=12345)
        with self.assertRaises(TransportFailure):
            await self.transport(PasswordAuth("invalid"), binding).connect()
        self.assertFalse(self.proxy_commands)
        for result in ((0, b"12346\n"), (1, b"12345\n"), (0, b"noise\n12345\n")):
            self.service_identity = result
            with self.assertRaises(TransportFailure) as caught:
                await self.transport(binding=binding).connect()
            self.assertEqual(caught.exception.code, "authorization_changed")
            self.assertFalse(caught.exception.retryable)
            self.assertFalse(self.opened)
            await self.until(lambda: not self.ssh_clients)
        self.service_identity = (0, b"12345\n")
        rpc = AppServer(self.transport(KeyAuth(self.client_key), binding), lambda *_: None)
        await rpc.connect()
        self.assertEqual(self.proxy_commands, ["/usr/bin/id -u"] * 4)
        self.assertEqual(self.opened, [str(self.path)])
        self.assertEqual(await rpc.call("thread/loaded/list", {}), {"data": [T]})
        await rpc.close()

    async def test_linux_default_daemon_start_reuses_same_ssh_connection(self):
        self.linux_start_fixture = True
        binding = replace(self.binding, socket_path=self.linux_default)
        checks = []
        transport = SSHAppServerTransport(
            binding, PasswordAuth(PASSWORD), authorize_start=lambda: checks.append(True)
        )
        self.transports.append(transport)
        rpc = AppServer(transport, lambda *_: None)
        await rpc.connect()
        self.assertEqual(await rpc.call("thread/loaded/list", {}), {"data": [T]})
        self.assertEqual(self.authentications, [("fixture", "password")])
        self.assertEqual(self.opened, [self.linux_default, self.linux_default])
        self.assertEqual(self.proxy_commands, [LINUX_SOCKET_PROBE_COMMAND, LINUX_DAEMON_START_COMMAND])
        self.assertEqual(checks, [True, True])
        await rpc.close()
        await self.until(lambda: not self.ssh_clients and not self.clients)
        second = SSHAppServerTransport(
            binding, KeyAuth(self.client_key), authorize_start=lambda: checks.append(True)
        )
        self.transports.append(second)
        second_rpc = AppServer(second, lambda *_: None)
        await second_rpc.connect()
        self.assertEqual(await second_rpc.call("thread/loaded/list", {}), {"data": [T]})
        self.assertEqual(self.proxy_commands, [LINUX_SOCKET_PROBE_COMMAND, LINUX_DAEMON_START_COMMAND])
        self.assertEqual(checks, [True, True])
        await second_rpc.close()

    async def test_host_key_mismatch_stops_before_credentials(self):
        wrong = replace(
            self.binding,
            host_public_key=asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )
        transport = self.transport(binding=wrong)
        with self.assertRaises(TransportFailure) as caught:
            await transport.connect()
        self.assertEqual(caught.exception.code, "ssh_host_identity")
        self.assertFalse(caught.exception.retryable)
        self.assertEqual(self.authentications, [])
        self.assertEqual(self.opened, [])
        await self.until(lambda: not self.ssh_clients)

    async def test_bad_credential_not_retried(self):
        transport = self.transport(PasswordAuth("synthetic-incorrect"))
        with self.assertRaises(TransportFailure) as caught:
            await transport.connect()
        self.assertEqual(caught.exception.code, "ssh_authentication")
        self.assertEqual(self.authentications, [("fixture", "password")])
        self.assertEqual(self.opened, [])
        with self.assertRaises(TransportFailure) as repeated:
            await transport.connect()
        self.assertEqual(repeated.exception.code, "credential_required")
        self.assertEqual(len(self.authentications), 1)
        wrong_key = self.transport(KeyAuth(asyncssh.generate_private_key("ssh-ed25519")))
        with self.assertRaises(TransportFailure) as caught:
            await wrong_key.connect()
        self.assertEqual(caught.exception.code, "ssh_authentication")
        self.assertEqual(self.authentications[-1], ("fixture", "key"))
        self.assertEqual(self.authentications.count(("fixture", "password")), 1)
        self.assertEqual(self.opened, [])

    async def test_refused_socket_and_invalid_binding(self):
        transport = self.transport(
            binding=replace(self.binding, socket_path=str(self.path.with_name("absent.sock")))
        )
        with self.assertRaises(TransportFailure) as caught:
            await transport.connect()
        self.assertEqual(caught.exception.code, "ssh_socket_unavailable")
        self.assertEqual(self.requests, [])
        with self.assertRaises(ValueError):
            replace(self.binding, username="root")
        for invalid in ("fixture.example", "0.0.0.0", "224.0.0.1"):
            with self.assertRaises(ValueError):
                replace(self.binding, address=invalid)
        for invalid in ("relative", "/tmp/../other.sock", "/tmp/test/", "/tmp/\x00.sock"):
            with self.assertRaises(ValueError):
                replace(self.binding, socket_path=invalid)

    async def test_local_peer_validation_and_cancelled_connection(self):
        with patch("codex_rc.server.config.os.geteuid", return_value=0):
            with self.assertRaises(ValueError):
                ServerConfig.from_env()
        regular = self.path.with_name("regular")
        regular.write_text("fixture")
        local = LocalUnixTransport(regular)
        with self.assertRaises(TransportFailure) as caught:
            await local.connect()
        self.assertEqual(caught.exception.code, "socket_identity")
        local = LocalUnixTransport(self.path)
        with patch("unix_transport_fixture.struct") as credentials:
            credentials.calcsize.return_value = 12
            credentials.unpack.return_value = (1, os.geteuid() + 1, 1)
            with self.assertRaises(TransportFailure) as peer:
                await local.connect()
            self.assertEqual(peer.exception.code, "socket_identity")
        self.assertEqual(self.requests, [])
        self.transports.append(local)
        rpc = AppServer(local, lambda *_: None)
        await rpc.connect()
        self.assertEqual(await rpc.call("thread/loaded/list", {}), {"data": [T]})
        await rpc.close()
        self.hold_socket = asyncio.Event()
        transport = self.transport()
        task = asyncio.create_task(transport.connect())
        await self.until(lambda: bool(self.opened))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await self.until(lambda: not self.ssh_clients and not self.clients)
        self.assertFalse(transport._pumps)

    async def test_runtime_stops_on_rejected_host_identity(self):
        wrong = replace(
            self.binding,
            host_public_key=asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )
        _, runtime, owner, _, target = await self.ssh_environment(wrong)
        with patch.object(runtime, "transport_factory", wraps=runtime.transport_factory) as factory:
            runtime.start(owner, target, str(uuid4()), PasswordAuth(PASSWORD))
            entry = runtime.active[target]
            await asyncio.wait_for(entry.task, 3)
        factory.assert_called_once()
        self.assertFalse(entry.manager.connected)
        self.assertEqual(self.authentications, [])
        self.assertNotIn(target, runtime.active)
        self.assertNotIn(target, runtime.recovering)
        self.assertEqual(runtime.status(owner, target)["errorCode"], "ssh_host_identity")

    async def test_dual_client_pending_replay_resolved_and_disconnect(self):
        await self.exercise_dual_clients(self.binding)

    async def test_windows_proxy_fixed_exec_and_dual_client_pending_replay(self):
        binding = ApprovedSSHBinding.windows_default(
            self.binding.address, self.binding.port, "Fixture", self.binding.host_public_key
        )
        await self.exercise_dual_clients(binding)
        self.assertEqual(self.proxy_commands, ["cmd.exe /d /c codex app-server proxy"])
        self.assertEqual(self.opened, [])
        self.assertEqual(set(self.authentications), {("fixture", "key")})

    async def test_windows_proxy_requires_pinned_host_and_reports_absence(self):
        binding = ApprovedSSHBinding.windows_default(
            self.binding.address, self.binding.port, "fixture", self.binding.host_public_key
        )
        wrong = replace(
            binding, host_public_key=asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        )
        with self.assertRaises(TransportFailure) as caught:
            await self.transport(binding=wrong).connect()
        self.assertEqual(caught.exception.code, "ssh_host_identity")
        self.assertFalse(self.proxy_commands)
        self.assertFalse(self.authentications)
        self.proxy_available = False
        with self.assertRaises(TransportFailure) as caught:
            await self.transport(binding=binding).connect()
        self.assertEqual(caught.exception.code, "ssh_windows_codex_unavailable")
        self.assertEqual(
            self.proxy_commands, ["cmd.exe /d /c codex app-server proxy", "cmd.exe /d /c codex --version"]
        )
        self.assertFalse(self.opened)
        await self.until(lambda: not self.ssh_clients and not self.clients)

    async def test_windows_proxy_distinguishes_daemon_and_handshake_failure_with_one_authentication(self):
        binding = ApprovedSSHBinding.windows_default(
            self.binding.address, self.binding.port, "fixture", self.binding.host_public_key
        )
        self.proxy_available = False
        self.windows_probe_results["cmd.exe /d /c codex --version"] = (0, b"codex-cli 0.168.0\r\n")
        for reply, expected in (
            ((1, b"fixture-private-profile"), "ssh_windows_daemon_unverified"),
            (
                (0, b'{"status":"running","socketPath":"fixture-private-profile"}'),
                "ssh_windows_proxy_handshake",
            ),
            ((0, b"x" * 8192), "ssh_windows_proxy_unavailable"),
        ):
            self.proxy_commands.clear()
            self.authentications.clear()
            self.windows_probe_results["cmd.exe /d /c codex app-server daemon version"] = reply
            with self.assertRaises(TransportFailure) as caught:
                await self.transport(binding=binding).connect()
            self.assertEqual(caught.exception.code, expected)
            self.assertNotIn("fixture-private-profile", str(caught.exception))
            self.assertEqual(self.authentications, [("fixture", "password")])
            self.assertEqual(
                self.proxy_commands,
                [
                    "cmd.exe /d /c codex app-server proxy",
                    "cmd.exe /d /c codex --version",
                    "cmd.exe /d /c codex app-server daemon version",
                ],
            )
            await self.until(lambda: not self.ssh_clients and not self.clients)

    def windows_cold_start_fixture(self):
        self.proxy_available = False
        self.windows_probe_results.update(
            {
                WINDOWS_VERSION_COMMAND: (0, b"codex-cli 0.175.0\r\n"),
                WINDOWS_DAEMON_VERSION_COMMAND: (1, b"fixture-private-profile"),
                WINDOWS_SOCKET_PROBE_COMMAND: (0, b"missing\r\n"),
            }
        )
        return ApprovedSSHBinding.windows_default(
            self.binding.address, self.binding.port, "fixture", self.binding.host_public_key
        )

    async def test_windows_default_daemon_starts_once_and_reuses_authenticated_connection(self):
        binding = self.windows_cold_start_fixture()
        self.windows_start_works = True
        checkpoints = []
        rpc = AppServer(
            self.transport(
                binding=binding, authorize_start=lambda: checkpoints.append(len(self.proxy_commands))
            ),
            lambda *_: None,
        )
        await rpc.connect()
        self.assertEqual(await rpc.call("thread/loaded/list", {}), {"data": [T]})
        self.assertEqual(self.authentications, [("fixture", "password")])
        self.assertEqual(
            self.proxy_commands,
            [
                WINDOWS_PROXY_COMMAND,
                WINDOWS_VERSION_COMMAND,
                WINDOWS_DAEMON_VERSION_COMMAND,
                WINDOWS_SOCKET_PROBE_COMMAND,
                WINDOWS_DAEMON_START_COMMAND,
                WINDOWS_PROXY_COMMAND,
            ],
        )
        self.assertEqual(checkpoints, [4, 5])
        await rpc.close()
        await self.until(lambda: not self.ssh_clients and not self.clients)

        self.proxy_commands.clear()
        healthy = self.transport(binding=binding, authorize_start=lambda: self.fail("Unexpected start"))
        await healthy.connect()
        self.assertEqual(self.proxy_commands, [WINDOWS_PROXY_COMMAND])

    async def test_windows_daemon_refuses_uncertain_state_or_revoked_authorization(self):
        binding = self.windows_cold_start_fixture()

        def revoked():
            raise PermissionError("fixture-private-authorization")

        for probe, authorize, expected in (
            ((1, b""), lambda: self.fail("Unexpected start"), "ssh_windows_daemon_unverified"),
            (
                (0, b"missing\r\nunexpected"),
                lambda: self.fail("Unexpected start"),
                "ssh_windows_daemon_unverified",
            ),
            ((0, b"missing\r\n"), None, "ssh_windows_daemon_unverified"),
            ((0, b"missing\r\n"), revoked, "authorization_changed"),
        ):
            with self.subTest(expected=expected, probe=probe):
                self.proxy_commands.clear()
                self.windows_probe_results[WINDOWS_SOCKET_PROBE_COMMAND] = probe
                with self.assertRaises(TransportFailure) as caught:
                    await self.transport(binding=binding, authorize_start=authorize).connect()
                self.assertEqual(caught.exception.code, expected)
                self.assertNotIn(WINDOWS_DAEMON_START_COMMAND, self.proxy_commands)
                await self.until(lambda: not self.ssh_clients and not self.clients)

    async def test_windows_daemon_start_failure_does_not_retry_start_or_expose_output(self):
        binding = self.windows_cold_start_fixture()
        for status, proxy_attempts in ((1, 1), (0, 2)):
            with self.subTest(status=status):
                self.proxy_commands.clear()
                self.windows_probe_results[WINDOWS_DAEMON_START_COMMAND] = (
                    status,
                    b"fixture-private-profile",
                )
                with self.assertRaises(TransportFailure) as caught:
                    await self.transport(binding=binding, authorize_start=lambda: None).connect()
                self.assertEqual(caught.exception.code, "ssh_windows_daemon_start_failed")
                self.assertFalse(caught.exception.retryable)
                self.assertEqual(self.proxy_commands.count(WINDOWS_DAEMON_START_COMMAND), 1)
                self.assertEqual(self.proxy_commands.count(WINDOWS_PROXY_COMMAND), proxy_attempts)
                await self.until(lambda: not self.ssh_clients and not self.clients)

    async def exercise_dual_clients(self, binding):
        # Local client simulates the native CLI over the same synthetic daemon.
        local = LocalUnixTransport(self.path)
        self.transports.append(local)
        native = AppServer(local, lambda *_: None)
        await native.connect()
        self.assertEqual(await native.call("thread/loaded/list", {}), {"data": [T]})
        # A Windows target must be remote in the registry. Route its reserved
        # test address only to this fixture's isolated loopback SSH server.
        approved = replace(binding, address="192.0.2.40") if binding.windows else binding
        _, runtime, owner, _, target = await self.ssh_environment(approved)
        if binding.windows:

            def loopback_wire(bound, credential, **kwargs):
                self.assertEqual(bound.address, approved.address)
                return self.transport(credential, replace(bound, address=binding.address), **kwargs)

            runtime.transport_factory = loopback_wire
        runtime.start(owner, target, str(uuid4()), KeyAuth(self.client_key))
        entry = runtime.active[target]
        self.tasks.append(entry.task)
        manager = entry.manager
        manager.allowlist = frozenset({T})
        await self.until(lambda: entry.online or entry.task.done())
        self.assertTrue(entry.online, runtime.status(owner, target)["errorCode"])
        await runtime.scan_loaded(entry, manager.epoch, lambda: True)
        await self.until(
            lambda: manager.synchronized and T in manager.states and bool(manager.states[T].pending)
        )
        self.assertEqual(list(manager.states), [T])
        self.assertEqual(len(self.clients), 2)
        # A synthetic daemon event models a terminal-side resolution; neither
        # client sends an approval result or executes a turn.
        for ws in list(self.clients):
            await ws.send(
                json.dumps({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}})
            )
        await self.until(lambda: not manager.states[T].pending)
        for conn in list(self.ssh_clients):
            conn.abort()
        await asyncio.wait_for(entry.task, 5)
        self.assertFalse(manager.connected)
        self.assertNotIn(target, runtime.active)
        self.assertEqual(await native.call("thread/loaded/list", {}), {"data": [T]})
        self.assertFalse(any(method is None or method.startswith("turn/") for method in self.requests))
        self.assertEqual(
            set(self.requests)
            - {
                "initialize",
                "thread/loaded/list",
                "thread/list",
                "thread/read",
                "thread/resume",
                "thread/turns/list",
            },
            set(),
        )
        await native.close()
