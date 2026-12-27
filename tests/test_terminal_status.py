"""Terminal history is a scoped, advisory projection; refresh never starts a shell."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException

from codex_rc.events import event_contract
from codex_rc.schemas import TerminalSlot
from codex_rc.server.terminal import bridge, Inspect
from codex_rc.server.terminal_mux import Managed, Refused
from codex_rc.server.terminal_status import TerminalInventory, project_terminals


def slot(n, state="idle", at=1, *, instance=None):
    return dict(slot=n, state=state, confirmedAt=at, instance=instance or str(n) * 32)


class TerminalStatusTests(unittest.IsolatedAsyncioTestCase):
    def test_inspect_contract_uses_the_same_fields_as_the_websocket_and_catalog(self):
        terminal = event_contract("v2")["x-ssh-terminal"]
        self.assertCountEqual(terminal["control"]["inspect"], set(Inspect.model_fields) - {"type"})
        self.assertIn("inspect?", terminal["server"]["ready"])
        self.assertEqual(terminal["server"]["inventory"], ["slots"])
        self.assertIn("slots?", terminal["server"]["status"])
        self.assertIn("confirmedAt?", terminal["server"]["ended"])
        self.assertEqual(terminal["slots"]["items"], TerminalSlot.model_json_schema())

    def setUp(self):
        self.scope = object()
        self.store = SimpleNamespace(
            scope=Mock(return_value=self.scope),
            has_terminals=AsyncMock(return_value=False),
            load_terminals=AsyncMock(return_value={}),
            save_terminal=AsyncMock(return_value=True),
        )
        self.account = ("user", "workspace")
        self.identity = AsyncMock(return_value=self.account)
        self.entry = SimpleNamespace(
            usage=SimpleNamespace(
                account_identity=self.identity, observed_account_scope=Mock(return_value="user:workspace")
            ),
            terminal_restricted=False,
            windows=False,
        )
        self.connections = SimpleNamespace(thread_store=self.store)
        self.managed = Managed("space-1", 1, "1" * 32, True)
        self.check = Mock()
        self.inventory = TerminalInventory(
            self.store, self.entry, "main", "space", Mock(), self.check, self.identity, self.account
        )

    async def test_batch_only_projects_returned_ids_no_probe_on_active_and_no_disclosure_after_change(self):
        rows = [{"id": str(i)} for i in range(100)]
        self.store.load_terminals.return_value = {"20": [slot(2)], "other": [slot(3)]}
        await project_terminals(self.connections, self.entry, rows, snapshot=True)
        self.identity.assert_not_awaited()
        self.store.has_terminals.assert_not_awaited()
        self.store.load_terminals.assert_awaited_once_with(self.scope, [str(i) for i in range(100)])
        self.assertEqual([item["id"] for item in rows if "terminalSlots" in item], ["20"])
        self.assertEqual(rows[20]["terminalSlots"][0].model_dump(), slot(2))
        self.store.has_terminals.return_value = True
        self.store.scope.side_effect = [self.scope, self.scope, object()]
        rows = [{"id": "20"}]
        await project_terminals(self.connections, self.entry, rows, snapshot=False)
        self.identity.assert_awaited_once()
        self.assertNotIn("terminalSlots", rows[0])

    async def test_unverified_principal_and_auxiliary_failure_do_not_discard_the_catalog(self):
        rows = [{"id": "20"}]
        self.store.has_terminals.return_value = True
        self.identity.return_value = None
        await project_terminals(self.connections, self.entry, rows, snapshot=False)
        self.store.load_terminals.assert_not_awaited()
        self.store.load_terminals.side_effect = HTTPException(503)
        await project_terminals(self.connections, self.entry, rows, snapshot=True)
        self.assertEqual(rows, [{"id": "20"}])

    async def test_confirmed_absence_is_distinct_from_unsupported_and_failed_pane_probes(self):
        self.store.load_terminals.return_value = {"main": [slot(1), slot(2), slot(3, "ended")]}
        with patch("codex_rc.server.terminal_status.discover", return_value=None):
            self.assertIsNone(await self.inventory.refresh())
            self.store.save_terminal.assert_not_awaited()
        with (
            patch("codex_rc.server.terminal_status.discover", return_value={1: "1" * 32}),
            patch.object(Managed, "status", side_effect=TimeoutError()),
        ):
            records = await self.inventory.refresh()
        self.assertEqual([item["state"] for item in records], ["unknown", "ended", "ended"])
        self.assertEqual(records[0]["confirmedAt"], 1)
        self.store.save_terminal.assert_awaited_once_with(
            self.scope, "main", 2, "2" * 32, "ended", records[1]["confirmedAt"], expected_instance="2" * 32
        )
        self.assertEqual(records[2]["confirmedAt"], 1)

    async def test_newer_discovery_wins_if_old_inspection_finishes_last(self):
        newer = slot(1, "active", at=50, instance="f" * 32)
        self.store.load_terminals.side_effect = [{"main": [slot(1)]}, {"main": [newer]}]
        self.store.save_terminal.return_value = False
        with patch.object(Managed, "status", return_value="idle"):
            self.assertEqual(await self.inventory.scan(known=({1: "1" * 32}, 45)), [newer])
        self.identity.return_value = ("other", "workspace")
        with self.assertRaisesRegex(Refused, "changed"):
            await self.inventory.refresh()

    async def test_missing_initial_observation_recovers_without_replacing_another_instance(self):
        self.store.save_terminal.side_effect = [False, True]
        self.assertTrue(await self.inventory.record(self.managed, "idle", 12))
        self.assertEqual(
            [call.kwargs["expected_instance"] for call in self.store.save_terminal.await_args_list],
            [self.managed.instance, None],
        )

    async def test_poll_reports_return_to_idle_after_manual_probe_observed_a_short_task(self):
        inspect = Mock()
        inspect.wait = AsyncMock(side_effect=[True, TimeoutError(), asyncio.CancelledError()])
        send = AsyncMock()
        with (
            patch.object(self.inventory, "scan", return_value=[slot(1, "idle", 10)]),
            patch.object(self.inventory, "refresh", return_value=[slot(1, "active", 14)]),
            patch.object(Managed, "status", return_value="idle"),
            patch("codex_rc.server.terminal_status.timestamp", return_value=18),
            patch("codex_rc.server.terminal_status.asyncio.sleep"),
            self.assertRaises(asyncio.CancelledError),
        ):
            await self.inventory.observe(self.managed, None, inspect, send)
        self.assertEqual(send.await_count, 3)
        send.assert_awaited_with(dict(type="status", state="idle", confirmedAt=18))

    async def test_poll_failure_keeps_previous_confirmation_until_positive_evidence(self):
        inspect = Mock()
        inspect.wait = AsyncMock(
            side_effect=[TimeoutError(), TimeoutError(), TimeoutError(), asyncio.CancelledError()]
        )
        send = AsyncMock()
        with (
            patch.object(self.inventory, "scan", return_value=[slot(1, "active", 10)]),
            patch.object(Managed, "status", side_effect=[TimeoutError(), TimeoutError(), "idle"]),
            patch("codex_rc.server.terminal_status.timestamp", side_effect=[20, 70_000, 80_000]),
            self.assertRaises(asyncio.CancelledError),
        ):
            await self.inventory.observe(self.managed, None, inspect, send)
        self.assertEqual(
            [call.args[0] for call in send.await_args_list[1:]],
            [
                dict(type="status", state="unknown", confirmedAt=10),
                dict(type="status", state="idle", confirmedAt=80_000),
            ],
        )
        self.store.save_terminal.assert_awaited_once()

    async def test_pty_eof_only_reports_end_after_verification_and_never_kills(self):
        process = Mock()
        process.stdout.read = AsyncMock(return_value=b"")
        for state in ["idle", "ended"]:
            ws = AsyncMock()
            ws.receive = asyncio.Event().wait
            with (
                patch.object(self.inventory, "observe", self.wait),
                patch.object(self.inventory, "refresh", return_value=[slot(1, state, 10)]),
                patch.object(Managed, "end") as kill,
            ):
                self.assertFalse(
                    await bridge(ws, process, self.check, self.managed, inventory=self.inventory)
                )
                kill.assert_not_awaited()
            if state == "ended":
                ws.send_json.assert_awaited_once_with({"type": "ended", "confirmedAt": 10})
            else:
                ws.send_json.assert_not_awaited()

    @staticmethod
    async def wait(*_):
        await asyncio.Event().wait()

    async def test_manual_inspection_does_not_feed_input_or_interrupt_a_pane(self):
        ws = AsyncMock()
        commands = asyncio.Queue()
        replies = asyncio.Queue()
        ws.receive = commands.get
        ws.send_json = replies.put
        process = Mock()
        process.stdout.read = self.wait
        with (
            patch(
                "codex_rc.server.terminal_status.discover", return_value={1: "1" * 32, 2: "2" * 32}
            ) as discover,
            patch.object(Managed, "status", return_value="idle"),
            patch.object(Managed, "end") as kill,
        ):
            task = asyncio.create_task(
                bridge(
                    ws,
                    process,
                    self.check,
                    self.managed,
                    inventory=self.inventory,
                    initial=({1: "1" * 32}, 10),
                )
            )
            self.assertEqual((await asyncio.wait_for(replies.get(), 2))["type"], "status")
            discover.assert_not_awaited()
            await commands.put({"type": "websocket.receive", "text": '{"type":"inspect"}'})
            report = await asyncio.wait_for(replies.get(), 2)
            self.assertEqual(report["type"], "inventory")
            self.assertEqual([item["slot"] for item in report["slots"]], [1, 2])
            await commands.put({"type": "websocket.disconnect"})
            self.assertFalse(await asyncio.wait_for(task, 2))
            self.identity.assert_awaited_once()
            process.stdin.write.assert_not_called()
            kill.assert_not_awaited()
