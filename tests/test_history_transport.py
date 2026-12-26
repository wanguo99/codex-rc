"""Independent history streams on the isolated SSH and App Server pair."""

import asyncio
import json
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from websockets.exceptions import ConnectionClosed

import test_transport as fixture
from codex_rc.domain import ThreadState
from codex_rc.server.history_channel import TargetAppServer
from codex_rc.server.ssh_connector import WINDOWS_DEFAULT_SOCKET, WINDOWS_PROXY_COMMAND
from codex_rc.sessions import SessionManager
from codex_rc.transport import HistoryTransportFactory, TransportFailure, connect_websocket


class HistoryTransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.lab = fixture.TransportTests()
        await self.lab.asyncSetUp()
        self.addAsyncCleanup(self.lab.asyncTearDown)
        self.authorize_start = Mock()

    async def start(self, *, windows=False, default_linux=False):
        binding = self.lab.binding
        if windows:
            binding = replace(binding, socket_path=WINDOWS_DEFAULT_SOCKET)
        if default_linux:
            self.lab.linux_start_fixture = self.lab.linux_started = True
            binding = replace(binding, socket_path=self.lab.linux_default)
        self.parent = self.lab.transport(binding=binding, authorize_start=self.authorize_start)
        self.assertIsInstance(self.parent, HistoryTransportFactory)
        with self.assertRaises(TransportFailure):
            self.parent.history_transport()
        self.primary = await self.parent.connect()

    async def read(self, ws, method="thread/loaded/list", params=None):
        async with asyncio.timeout(5):
            await ws.send(json.dumps({"id": "fixture", "method": method, "params": params or {}}))
            return json.loads(await ws.recv())["result"]["data"]

    async def test_workspace_routing_ready_preserves_both_streams_across_history_pages(self):
        notice = json.dumps(
            {
                "method": "account/updated",
                "params": {"authMode": "chatgpt", "planType": "plus", "reason": "workspaceRoutingReady"},
            }
        )
        identities, turn_reads, item_reads = [], [], []

        async def handle(ws):
            async for raw in ws:
                request = json.loads(raw)
                if "id" not in request:
                    continue
                method, params = request["method"], request.get("params", {})
                result = {}
                if method == "account/read":
                    identities.append((ws, params["refreshToken"]))
                    result = {
                        "account": {"type": "chatgpt"},
                        "userId": "synthetic-native-user",
                        "workspaceRouting": {"chatgptAccountId": "synthetic-account"},
                    }
                elif method == "thread/turns/list":
                    turn_reads.append(ws)
                    await ws.send(notice)
                    turn = {"id": "turn", "status": "completed", "itemsView": "notLoaded", "items": []}
                    result = {"data": [turn], "nextCursor": None}
                elif method == "thread/items/list":
                    cursor = params.get("cursor")
                    item_reads.append((ws, cursor))
                    await ws.send(notice)
                    label = "older" if cursor else "latest"
                    item = {"id": label, "type": "agentMessage", "text": label}
                    result = {
                        "data": [{"turnId": "turn", "item": item}],
                        "nextCursor": None if cursor else "older",
                    }
                elif method == "thread/loaded/list":
                    result = {"data": [fixture.T]}
                await ws.send(json.dumps({"id": request["id"], "result": result}))

        manager = SessionManager()
        rpc = manager.rpc = TargetAppServer(self.lab.transport(), manager.event)
        self.addAsyncCleanup(rpc.close)
        with patch.object(self.lab.daemon, "handler", handle):
            await rpc.connect()
            manager.connected = manager.synchronized = True
            manager.verified.add(fixture.T)
            manager.states[fixture.T] = ThreadState(fixture.T, fixture.metadata(fixture.T), attached=True)
            epoch = manager.epoch
            first = await manager.history.transcript(fixture.T, None, limit=1)
            self.assertTrue(first["nextCursor"])
            second = await manager.history.transcript(fixture.T, first["nextCursor"], limit=1)
            self.assertIsNone(second["nextCursor"])
            self.assertEqual([p["turns"][0]["items"][0]["id"] for p in (first, second)], ["latest", "older"])
            self.assertEqual(manager.epoch, epoch)
            self.assertTrue(manager.synchronized)
            self.assertEqual(
                await manager.ensure_connected().call("thread/loaded/list", {}), {"data": [fixture.T]}
            )

        primary, history = turn_reads[0], item_reads[0][0]
        self.assertIsNot(primary, history)
        self.assertEqual(identities, [(primary, False), (history, False)])
        self.assertEqual(turn_reads, [primary, primary])
        self.assertEqual(item_reads, [(history, None), (history, "older")])
        self.assertEqual(self.lab.authentications, [("fixture", "password")])
        self.assertEqual(self.lab.opened, [str(self.lab.path)] * 2)

    async def exercise(self, *, windows=False):
        await self.start(windows=windows)
        history = self.parent.history_transport()
        self.assertNotIsInstance(history, HistoryTransportFactory)
        secondary = await history.connect()
        with self.assertRaises(TransportFailure):
            self.parent.history_transport()
        with self.assertRaises(TransportFailure):
            await history.connect()
        self.assertEqual(secondary.protocol.max_size, 32 * 1024 * 1024)
        self.lab.command_output = "synthetic history output"
        live, items = await asyncio.gather(
            self.read(self.primary),
            self.read(
                secondary,
                "thread/items/read",
                {"threadId": fixture.T, "turnId": "turn", "itemIds": ["cmd"]},
            ),
        )
        self.assertEqual(live, [fixture.T])
        self.assertEqual(items[0]["item"]["aggregatedOutput"], self.lab.command_output)
        self.assertEqual(len(self.lab.ssh_clients), 1)
        self.assertEqual(len(self.lab.clients), 2)
        self.assertEqual(self.lab.authentications, [("fixture", "password")])
        self.assertEqual(self.lab.opened, [] if windows else [str(self.lab.path)] * 2)
        self.assertEqual(self.lab.proxy_commands, [WINDOWS_PROXY_COMMAND] * 2 if windows else [])
        self.authorize_start.assert_not_called()
        await history.close()
        await history.close()
        await self.lab.until(lambda: len(self.lab.clients) == 1)
        self.assertEqual(await self.read(self.primary), [fixture.T])
        with self.assertRaises(TransportFailure):
            await history.connect()
        replacement = self.parent.history_transport()
        await replacement.connect()
        await self.parent.close()
        await self.lab.until(lambda: not self.lab.ssh_clients and not self.lab.clients)
        self.assertFalse(replacement._pumps)
        with self.assertRaises(TransportFailure):
            self.parent.history_transport()

    async def test_linux_channel_shares_ssh_but_closes_independently(self):
        await self.exercise()

    async def test_windows_channel_uses_only_the_fixed_proxy(self):
        await self.exercise(windows=True)

    async def test_no_new_channel_after_primary_websocket_exits(self):
        await self.start()
        reserved = self.parent.history_transport()
        await self.primary.close()
        with self.assertRaises(TransportFailure):
            await reserved.connect()
        with self.assertRaises(TransportFailure):
            self.parent.history_transport()
        self.assertEqual(self.lab.opened, [str(self.lab.path)])

    async def test_oversize_history_message_closes_only_the_secondary(self):
        await self.start()
        await self.lab.until(lambda: len(self.lab.clients) == 1)
        live_peers = set(self.lab.clients)
        history = self.parent.history_transport()
        secondary = await history.connect()
        await self.lab.until(lambda: len(self.lab.clients) == 2)
        (peer,) = self.lab.clients - live_peers
        # Send one fragmented, highly compressible message over the real bridge.
        # Reuse a single buffer rather than materializing a 33 MiB JSON string.
        async with asyncio.timeout(10):
            await peer.send(["x" * (1024 * 1024)] * 33)
            with self.assertRaises(ConnectionClosed) as caught:
                await secondary.recv()
        self.assertEqual(caught.exception.sent.code, 1009)
        await history.close()
        self.assertEqual(await self.read(self.primary), [fixture.T])
        await self.parent.history_transport().connect()
        self.assertEqual(len(self.lab.authentications), 1)

    async def test_missing_linux_socket_never_probes_or_starts_the_daemon(self):
        await self.start(default_linux=True)
        self.lab.linux_started = False
        with self.assertRaises(TransportFailure):
            await self.parent.history_transport().connect()
        self.assertEqual(self.lab.opened, [self.lab.linux_default] * 2)
        self.assertEqual(self.lab.proxy_commands, [])
        self.authorize_start.assert_not_called()
        self.assertEqual(await self.read(self.primary), [fixture.T])

    async def test_windows_handshake_failure_never_diagnoses_or_reauthenticates(self):
        await self.start(windows=True)
        self.lab.proxy_available = False
        history = self.parent.history_transport()
        with self.assertRaises(TransportFailure):
            await history.connect()
        self.assertFalse(history._pumps)
        self.assertEqual(self.lab.proxy_commands, [WINDOWS_PROXY_COMMAND] * 2)
        self.authorize_start.assert_not_called()
        self.assertEqual(await self.read(self.primary), [fixture.T])
        self.lab.proxy_available = True
        await self.parent.history_transport().connect()
        self.assertEqual(len(self.lab.authentications), 1)

    async def test_cancelling_handshake_releases_channel_and_leaves_primary_live(self):
        await self.start()
        history = self.parent.history_transport()
        started = asyncio.Event()

        async def hold(sock):
            ws = await connect_websocket(sock)
            try:
                started.set()
                await asyncio.Future()
            finally:
                await ws.close()

        with patch("codex_rc.server.ssh_connector.connect_websocket", hold):
            task = asyncio.create_task(history.connect())
            await asyncio.wait_for(started.wait(), 5)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertFalse(history._pumps)
        self.assertIsNone(history._channel)
        self.assertIsNone(history._local)
        self.assertEqual(await self.read(self.primary), [fixture.T])
        await self.parent.history_transport().connect()
        self.assertEqual(len(self.lab.authentications), 1)

    async def test_cancellation_discards_a_late_ssh_channel_confirmation(self):
        await self.start()
        started, confirmed = asyncio.Event(), asyncio.Event()
        channel = Mock()

        async def late_open(path, *, encoding):
            self.assertEqual(path, str(self.lab.path))
            self.assertIsNone(encoding)
            started.set()
            await confirmed.wait()
            return None, channel

        with patch.object(self.parent._ssh, "open_unix_connection", late_open):
            task = asyncio.create_task(self.parent.history_transport().connect())
            await asyncio.wait_for(started.wait(), 5)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            with self.assertRaises(TransportFailure):
                self.parent.history_transport()
            confirmed.set()
            await self.lab.until(lambda: channel.close.called and self.parent._history is None)
        channel.close.assert_called_once_with()
        self.assertEqual(await self.read(self.primary), [fixture.T])
        await self.parent.history_transport().connect()

    async def test_immediate_read_after_cancel_waits_for_retired_ssh_open(self):
        parent = self.lab.transport()
        rpc = TargetAppServer(parent, lambda *_: None)
        self.addAsyncCleanup(rpc.close)
        await rpc.connect()
        started, confirmed = asyncio.Event(), asyncio.Event()
        channel = Mock()
        params = {"threadId": fixture.T, "turnId": "turn", "itemIds": ["cmd"]}

        async def late_open(path, *, encoding):
            started.set()
            await confirmed.wait()
            return None, channel

        with patch.object(parent._ssh, "open_unix_connection", late_open):
            abandoned = asyncio.create_task(rpc.call("thread/items/read", params))
            await asyncio.wait_for(started.wait(), 2)
            abandoned.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await abandoned
        fresh = asyncio.create_task(rpc.call("thread/items/read", params))
        try:
            self.assertEqual(await rpc.call("thread/loaded/list", {}), {"data": [fixture.T]})
            self.assertEqual(self.lab.opened, [str(self.lab.path)])
        finally:
            confirmed.set()
        result = await asyncio.wait_for(fresh, 5)
        self.assertEqual(result["data"][0]["item"]["id"], "cmd")
        self.assertEqual(self.lab.requests.count("thread/items/read"), 1)
        self.assertEqual(self.lab.requests.count("account/read"), 2)
        self.assertEqual(self.lab.authentications, [("fixture", "password")])
        channel.close.assert_called_once_with()

    async def test_parent_close_interrupts_pending_channel_open(self):
        await self.start()
        self.lab.hold_socket = asyncio.Event()
        history = self.parent.history_transport()
        task = asyncio.create_task(history.connect())
        await self.lab.until(lambda: len(self.lab.opened) == 2)
        await asyncio.wait_for(self.parent.close(), 4)
        with self.assertRaises(TransportFailure):
            await task
        self.assertFalse(history._pumps)
        self.assertIsNone(self.parent._history)
        await self.lab.until(lambda: not self.lab.ssh_clients and not self.lab.clients)
