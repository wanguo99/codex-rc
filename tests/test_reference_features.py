"""Isolated extension contracts; fake RPC only, never real user sessions."""

import unittest
from pathlib import Path
from unittest.mock import AsyncMock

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
