"""Service update signals are limited to an actual switch and bound event streams."""

import asyncio
import os
import socket
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import uvicorn

from central_catalog_fixture import CatalogFixture
from codex_rc.__main__ import ServiceServer, _staged_update
from codex_rc.portable import _prepare_tls
from test_commercial_runtime_events import Workspace


class PublisherSignal(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.executable = root / "codex-rc"
        self.old = root / "codex-rc.old"
        self.journal = root / "publish-transaction.json"
        self.executable.touch()

    def test_only_a_prepared_switch_of_the_running_binary(self):
        self.assertFalse(_staged_update(self.executable))
        self.journal.write_text('{"phase":"prepared"}')
        self.old.touch()
        self.assertFalse(_staged_update(self.executable))
        self.old.unlink()
        self.old.hardlink_to(self.executable)
        self.assertTrue(_staged_update(self.executable))
        for data in ('{"phase":"switching"}', "{}", "[]", "{", " " * 4097 + '{"phase":"prepared"}'):
            self.journal.write_text(data)
            self.assertFalse(_staged_update(self.executable))
        self.journal.unlink()
        self.assertFalse(_staged_update(self.executable))

    async def test_ordinary_shutdown_and_stalled_workbench(self):
        async def stalled():
            await asyncio.Event().wait()

        notice = AsyncMock(side_effect=stalled)
        server = ServiceServer(uvicorn.Config(SimpleNamespace(state=SimpleNamespace(announce_update=notice))))
        self.enterContext(patch.object(sys, "executable", str(self.executable)))
        self.enterContext(patch.object(sys, "frozen", True, create=True))
        shutdown = self.enterContext(patch.object(uvicorn.Server, "shutdown", new_callable=AsyncMock))
        await server.shutdown()
        notice.assert_not_awaited()
        shutdown.assert_awaited_once()
        self.old.hardlink_to(self.executable)
        self.journal.write_text('{"phase":"prepared"}')
        with self.assertLogs(level="WARNING"):
            await asyncio.wait_for(server.shutdown(sockets=[]), 2)
        notice.assert_awaited_once()
        self.assertEqual(shutdown.await_count, 2)
        shutdown.assert_awaited_with(sockets=[])


class ListenerShutdown(unittest.IsolatedAsyncioTestCase):
    async def start_listener(self, app):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch.dict(
            os.environ, {"CODEX_RC_LAN_HOST": "", "CODEX_RC_TLS_CERT": "", "CODEX_RC_TLS_KEY": ""}
        ):
            _prepare_tls(root)
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=0,
            ssl_certfile=str(root / "tls.crt"),
            ssl_keyfile=str(root / "tls.key"),
            timeout_graceful_shutdown=1,
            lifespan="off",
            log_config=None,
            access_log=False,
            ws="none",
        )
        config.load()
        server = ServiceServer(config)
        server.lifespan = config.lifespan_class(config)
        await server.startup()
        listener = server.servers[0]
        self.addCleanup(listener.close)
        return server, listener.sockets[0].getsockname(), root

    @unittest.skipUnless(
        hasattr(asyncio.Server, "abort_clients"), "requires the packaged asyncio listener API"
    )
    async def test_unfinished_tls_handshake_does_not_exhaust_shutdown(self):
        async def app(scope, receive, send):
            self.fail("unnegotiated TLS reached ASGI")

        server, address, _ = await self.start_listener(app)
        reader, writer = await asyncio.open_connection(*address)
        try:
            writer.write(b"\x16\x03")
            await writer.drain()
            await asyncio.sleep(0.05)
            self.assertFalse(server.server_state.tasks)
            self.assertFalse(server.server_state.connections)
            with self.assertNoLogs("uvicorn.error", level="WARNING"):
                await asyncio.wait_for(server.shutdown(), 2)
            self.assertEqual(await asyncio.wait_for(reader.read(), 1), b"")
        finally:
            writer.close()
            await writer.wait_closed()

    @unittest.skipUnless(
        hasattr(asyncio.Server, "abort_clients"), "requires the packaged asyncio listener API"
    )
    async def test_tls_peer_that_never_answers_close_notify(self):
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2")]})
            await send({"type": "http.response.body", "body": b"OK"})

        server, address, root = await self.start_listener(app)

        def request():
            context = ssl.create_default_context(cafile=str(root / "tls.crt"))
            with socket.create_connection(address, timeout=3) as raw:
                peer = context.wrap_socket(raw, server_hostname="localhost")
                peer.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
                data = b""
                while not data.endswith(b"OK"):
                    chunk = peer.recv(4096)
                    if not chunk:
                        raise AssertionError("response truncated")
                    data += chunk
                return peer

        peer = await asyncio.to_thread(request)
        self.addCleanup(peer.close)
        self.assertFalse(server.server_state.tasks)
        with self.assertNoLogs("uvicorn.error", level="WARNING"):
            await asyncio.wait_for(server.shutdown(), 2)

    async def test_response_finishes_before_shutdown_even_after_idle_cutoff(self):
        ready = asyncio.Event()
        finish = asyncio.Event()

        async def app(scope, receive, send):
            ready.set()
            await finish.wait()
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2")]})
            await send({"type": "http.response.body", "body": b"OK"})

        server, address, root = await self.start_listener(app)
        context = ssl.create_default_context(cafile=str(root / "tls.crt"))
        reader, writer = await asyncio.open_connection(*address, ssl=context, server_hostname="localhost")
        try:
            writer.write(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
            await writer.drain()
            await asyncio.wait_for(ready.wait(), 2)
            with self.assertNoLogs("uvicorn.error", level="WARNING"):
                stopping = asyncio.create_task(server.shutdown())
                await asyncio.sleep(0.85)
                self.assertFalse(stopping.done())
                finish.set()
                self.assertTrue((await asyncio.wait_for(reader.read(), 2)).endswith(b"OK"))
                await asyncio.wait_for(stopping, 2)
        finally:
            finish.set()
            writer.close()
            await writer.wait_closed()

    async def test_stalled_application_task_still_reports_the_real_timeout(self):
        async def app(scope, receive, send):
            self.fail("no HTTP client expected")

        server, _, _ = await self.start_listener(app)
        task = asyncio.create_task(asyncio.Event().wait())
        server.server_state.tasks.add(task)
        try:
            with self.assertLogs("uvicorn.error", level="ERROR") as logs:
                await asyncio.wait_for(server.shutdown(), 2)
            self.assertIn("Cancel 1 running task", logs.output[0])
            with self.assertRaises(asyncio.CancelledError):
                await task
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


class WorkbenchNotice(CatalogFixture):
    async def assert_update(self, stream):
        self.assertEqual(
            await stream.event("service.updating"), {"type": "service.updating", "schemaVersion": 2}
        )
        frame = await asyncio.wait_for(stream.outgoing.get(), 2)
        self.assertEqual(frame, {"type": "websocket.close", "code": 1012, "reason": ""})

    async def test_signal_reaches_multiple_workbenches_and_retries(self):
        first = Workspace(self, self.a)
        second = Workspace(self, self.b)
        await asyncio.gather(first.event(), second.event())
        await asyncio.wait_for(self.app.state.announce_update(), 2)
        await self.assert_update(first)
        await self.assert_update(second)
        with patch.object(self.runtime, "restore_after_login") as restore:
            retry = Workspace(self, self.a)
            await self.assert_update(retry)
            restore.assert_not_called()
        self.assertFalse(self.app.state.central_user_watchers)
        await asyncio.wait_for(self.app.state.announce_update(), 1)
