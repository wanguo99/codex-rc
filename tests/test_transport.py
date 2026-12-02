"""Actual loopback SSH handshake + synthetic App Server, never a real CLI account."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import asyncssh
from websockets.asyncio.server import unix_serve
from websockets.exceptions import ConnectionClosed

from codex_rc.central.ssh_connector import ApprovedSSHBinding, KeyAuth, PasswordAuth, SSHStreamLocalTransport
from codex_rc.rpc import AppServer
from codex_rc.config import Config
from codex_rc.sessions import SessionManager
from codex_rc.transport import LocalUnixTransport, TransportFailure
from test_sessions import APPROVAL, T, metadata

PASSWORD = "synthetic-ssh-fixture-only"


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "app-server.sock"
        self.clients = set()
        self.ssh_clients = set()
        self.authentications = []
        self.opened = []
        self.requests = []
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
            IsolatedSSH, "127.0.0.1", 0, server_host_keys=[self.host_key], config=None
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

    def transport(self, credential=None, binding=None):
        result = SSHStreamLocalTransport(binding or self.binding, credential or PasswordAuth(PASSWORD))
        self.transports.append(result)
        return result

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
                elif method == "thread/list":
                    result = {"data": [metadata(i) for i in params.get("includedThreadIds", [])]}
                elif method == "thread/read":
                    result = {"thread": metadata(T)}
                elif method == "thread/resume":
                    result = {"thread": metadata(T), "initialTurnsPage": {"data": []}}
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
        self.assertNotIn(PASSWORD, repr(PasswordAuth(PASSWORD)))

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
        with patch("codex_rc.config.os.geteuid", return_value=0):
            with self.assertRaises(ValueError):
                Config.from_env()
        regular = self.path.with_name("regular")
        regular.write_text("fixture")
        local = LocalUnixTransport(regular)
        with self.assertRaises(TransportFailure) as caught:
            await local.connect()
        self.assertEqual(caught.exception.code, "socket_identity")
        local = LocalUnixTransport(self.path)
        with patch("codex_rc.transport.struct") as credentials:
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

    async def test_manager_stops_on_rejected_host_identity(self):
        wrong = replace(
            self.binding,
            host_public_key=asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )
        attempts = []

        def factory():
            attempts.append(True)
            return self.transport(binding=wrong)

        manager = SessionManager(self.path, frozenset({T}), transport_factory=factory)
        await asyncio.wait_for(manager.run(), 3)
        self.assertEqual(attempts, [True])
        self.assertFalse(manager.connected)
        self.assertEqual(self.authentications, [])
        self.assertIsNone(manager.rpc)

    async def test_dual_client_pending_replay_resolved_and_disconnect(self):
        # Local client simulates the native CLI over the same synthetic daemon.
        local = LocalUnixTransport(self.path)
        self.transports.append(local)
        native = AppServer(local, lambda *_: None)
        await native.connect()
        self.assertEqual(await native.call("thread/loaded/list", {}), {"data": [T]})
        transport = self.transport(KeyAuth(self.client_key))
        manager = SessionManager(
            self.path, frozenset({T}), transport_factory=lambda: transport, reconnect=False
        )
        task = asyncio.create_task(manager.run())
        self.tasks.append(task)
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
        await asyncio.wait_for(task, 5)
        self.assertFalse(manager.connected)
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
