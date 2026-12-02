"""Isolated extension contracts; fake RPC only, never real user sessions."""

import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from codex_rc.advanced_lifecycle import AdvancedLifecycle
from codex_rc.domain import Conflict, ThreadState
from codex_rc.history_search import HistorySearch
from codex_rc.sessions import SessionManager


class ReferenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.m = SessionManager(Path("/unused"))
        self.m.connected = self.m.synchronized = True
        self.meta = {"id": "fixture", "cwd": "/fixture/project", "source": "cli", "status": {"type": "idle"}}
        self.state = ThreadState("fixture", self.meta, attached=True)
        self.m.states["fixture"] = self.state
        self.m.rpc = AsyncMock()

    async def test_search_is_scoped_paged_and_excludes_tools(self):
        service = HistorySearch(self.m)
        self.m.rpc.call.return_value = {
            "data": [
                {"turnId": "turn", "item": {"id": "tool", "type": "commandExecution", "command": "Needle"}},
                {
                    "turnId": "turn",
                    "item": {"id": "msg", "type": "agentMessage", "text": "Test NEEDLE 回复"},
                    "startedAtMs": 1234,
                },
            ],
            "nextCursor": "native",
        }
        page = await service.page("fixture", "needle", None)
        self.assertEqual(page["scanned"], 2)
        self.assertEqual([item["itemId"] for item in page["matches"]], ["msg"])
        self.assertEqual(page["matches"][0]["startedAtMs"], 1234)
        with self.assertRaises(Conflict):
            await service.page("fixture", "different", page["nextCursor"])
        with self.assertRaises(KeyError):
            await service.page("other", "needle", None)
        self.m.rpc.call.return_value = {"data": [], "nextCursor": None}
        await service.page("fixture", "needle", page["nextCursor"])
        self.assertEqual(self.m.rpc.call.call_args.args[1]["cursor"], "native")
        self.m.epoch = "new-generation"
        with self.assertRaises(Conflict):
            await service.page("fixture", "needle", page["nextCursor"])

    async def test_disabled_advanced_actions_make_no_rpc(self):
        service = AdvancedLifecycle(self.m)
        with self.assertRaises(Conflict):
            await service.fork("fixture", "turn")
        with self.assertRaises(Conflict):
            await service.compact("fixture")
        self.m.rpc.call.assert_not_awaited()

    async def test_simulated_advanced_contract_never_starts_turn(self):
        calls = []

        async def rpc(method, params):
            calls.append((method, params))
            if method == "thread/read":
                return {"thread": self.meta}
            if method == "thread/turns/list":
                return {"data": [{"id": "turn", "status": "completed"}]}
            if method == "thread/fork":
                return {"thread": self.meta | {"id": "forked"}}
            return {}

        self.m.rpc.call.side_effect = rpc
        service = AdvancedLifecycle(self.m, enabled=True)
        with self.assertRaises(Conflict):
            await service.fork("fixture", "not-completed")
        self.assertEqual(await service.fork("fixture", "turn"), "forked")
        self.assertIs(self.m.states["fixture"], self.state)
        self.assertIn(
            (
                "thread/fork",
                {
                    "threadId": "fixture",
                    "lastTurnId": "turn",
                    "deferGoalContinuation": True,
                    "attachToSource": False,
                },
            ),
            calls,
        )
        await service.compact("fixture")
        self.assertIn(("thread/compact/start", {"threadId": "fixture"}), calls)
        self.state.active_turn = "active"
        with self.assertRaises(Conflict):
            await service.compact("fixture")
        self.assertFalse(any(method == "turn/start" for method, _ in calls))
