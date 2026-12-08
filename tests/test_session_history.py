"""Read-only conversation history and transcript regression tests."""

import json
import unittest
from pathlib import Path

from codex_rc.sessions import Conflict, SessionManager, ThreadState
from codex_rc.rpc import RpcError
from codex_rc.session_history import completed_duration
from extension_fixtures import FIXTURE_TIME, chat_entries
from test_sessions import T, OTHER, metadata


class SessionHistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_text_pages_and_on_demand_turn_activity_are_separate(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        m.states[T] = ThreadState(T, metadata())
        m.connected = True
        m.rpc = AsyncMock()
        rows = [
            {"turnId": "turn", "item": {"type": "agentMessage", "id": "reply", "text": "Fixture reply"}},
            {
                "turnId": "turn",
                "item": {
                    "type": "fileChange",
                    "id": "diff",
                    "changes": [{"path": "fixture.py", "diff": "fixture diff"}],
                },
            },
            {
                "turnId": "turn",
                "item": {
                    "type": "commandExecution",
                    "id": "command",
                    "command": "fixture command",
                    "aggregatedOutput": "fixture output",
                    "commandActions": [
                        {
                            "type": "read",
                            "command": "fixture command",
                            "name": "fixture.py",
                            "path": "/fixture/fixture.py",
                        },
                        {"type": "unknown", "command": "fixture extra"},
                    ],
                },
            },
            {
                "turnId": "turn",
                "item": {
                    "type": "userMessage",
                    "id": "user",
                    "content": [{"type": "text", "text": "Fixture question"}],
                },
            },
            {"turnId": "older", "item": {"type": "agentMessage", "id": "older", "text": "Earlier fixture"}},
        ]

        async def page(method, params, **kwargs):
            if method == "thread/turns/list":
                self.assertEqual(params["itemsView"], "notLoaded")
                return {"data": []}
            self.assertEqual(method, "thread/items/list")
            records = [
                entry for entry in rows if not params.get("turnId") or entry["turnId"] == params["turnId"]
            ]
            start = int(params.get("cursor") or 0)
            end = min(start + params["limit"], len(records))
            return {"data": records[start:end], "nextCursor": str(end) if end < len(records) else None}

        m.rpc.call.side_effect = page
        messages = await m.history.transcript(T, None, 2, "messages")
        self.assertEqual([i["id"] for t in messages["turns"] for i in t["items"]], ["user", "reply"])
        self.assertTrue(messages["turns"][0]["hasActivity"])
        self.assertNotIn("fixture output", json.dumps(messages))
        self.assertNotIn("fixture diff", json.dumps(messages))
        self.assertTrue(all("turnId" not in c.args[1] for c in m.rpc.call.call_args_list))
        older = await m.history.transcript(T, messages["nextCursor"], 2, "messages")
        self.assertEqual(older["turns"][0]["items"][0]["id"], "older")
        activity = await m.history.turn_activity(T, "turn", None, 2)
        self.assertEqual([i["id"] for i in activity["items"]], ["command", "diff"])
        self.assertEqual(activity["items"][0]["output"], "fixture output")
        self.assertEqual(activity["items"][0]["activityActions"], [{"type": "read", "text": "fixture.py"}])
        self.assertEqual(m.rpc.call.call_args_list[-1].args[1]["turnId"], "turn")
        with self.assertRaises(KeyError):
            await m.history.turn_activity(OTHER, "turn", None, 2)

    async def test_transcript_preserves_per_item_times_when_live_cache_lacks_them(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        s = ThreadState(T, metadata())
        m.states[T] = s
        s.put_item("fixture-turn", {"id": "reply", "type": "agentMessage", "text": "Live fixture"})
        m.connected = True
        m.rpc = AsyncMock()
        m.rpc.call.return_value = {"data": list(reversed(chat_entries())), "nextCursor": None}
        data = await m.history.transcript(T, None, 30, "messages")
        self.assertNotIn("deferOutput", m.rpc.call.call_args.args[1])
        items = {i["id"]: i for i in data["turns"][0]["items"]}
        self.assertEqual(items["prompt"]["startedAtMs"], FIXTURE_TIME)
        self.assertEqual(items["reply"]["startedAtMs"], FIXTURE_TIME + 1000)
        self.assertEqual(items["reply"]["text"], "Live fixture")
        self.assertNotIn("startedAtMs", items["next"])
        self.assertEqual(items["next"]["completedAtMs"], FIXTURE_TIME + 4000)
        self.assertNotIn("startedAtMs", items["unknown"])

    async def test_live_turn_completion_retains_native_duration_and_timestamp(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        state = m.states[T] = ThreadState(T, metadata())
        m.connected = True
        m.rpc = AsyncMock()
        m.rpc.call.return_value = {
            "data": [{"turnId": "turn", "item": {"type": "agentMessage", "id": "reply", "text": "Fixture"}}]
        }
        state.absorb_turn({"id": "turn", "status": "inProgress", "startedAt": 1000, "items": []})
        running = (await m.history.transcript(T, None, view="messages"))["turns"][0]
        self.assertEqual(running["status"], "inProgress")
        self.assertIsNone(running["durationMs"])
        state.apply(
            {
                "method": "turn/completed",
                "params": {
                    "threadId": T,
                    "turn": {
                        "id": "turn",
                        "status": "completed",
                        "completedAt": 1330,
                        "durationMs": 330250,
                        "items": [],
                    },
                },
            }
        )
        for _ in range(2):
            done = (await m.history.transcript(T, None, view="messages"))["turns"][0]
            self.assertEqual(done["status"], "completed")
            self.assertEqual(done["completedAt"], 1330)
            self.assertEqual(done["durationMs"], 330250)
        self.assertTrue(all(call.args[0] == "thread/items/list" for call in m.rpc.call.call_args_list))
        self.assertIsNone(completed_duration({"status": "completed", "completedAt": 1330}))
        self.assertIsNone(
            completed_duration({"status": "interrupted", "completedAt": 1330, "durationMs": 1000})
        )

    async def test_fresh_thread_history_is_empty_until_first_message(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        state = m.states[T] = ThreadState(T, metadata(), attached=True)
        m.connected = True
        m.rpc = AsyncMock()
        materialized = False

        async def call(method, params, **kwargs):
            self.assertEqual(params["threadId"], T)
            if method == "thread/items/list":
                if params.get("turnId"):
                    self.assertEqual(params["deferOutput"], {"commandExecution": True, "mcpToolCall": True})
                else:
                    self.assertNotIn("deferOutput", params)
                if materialized:
                    return {"data": list(reversed(chat_entries())), "nextCursor": None}
                raise RpcError(-32601, "RPC error", reason="items_list_unavailable")
            self.assertEqual(method, "thread/turns/list")
            raise RpcError(-32600, "RPC error", reason="history_not_materialized")

        m.rpc.call.side_effect = call
        self.assertEqual(
            await m.history.transcript(T, None, 30, "messages"), {"turns": [], "nextCursor": None}
        )
        self.assertEqual(await m.history.turns_page(T, None), {"turns": [], "nextCursor": None})
        self.assertEqual(await m.history.last_message_time(T), {"lastMessageAt": None})
        from codex_rc.history_search import HistorySearch

        search = await HistorySearch(m).page(T, "fixture", None)
        self.assertEqual(search["matches"], [])
        self.assertEqual(search["scanned"], 0)
        self.assertIsNone(search["nextCursor"])
        self.assertTrue(state.attached)
        materialized = True
        self.assertTrue((await m.history.transcript(T, None, 30, "messages"))["turns"])
        await m.history.transcript(T, None, 30, "messages", "fixture-turn")

    async def test_blank_history_fallback_does_not_hide_other_errors_or_nonempty_history(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        state = m.states[T] = ThreadState(T, metadata(), attached=True)
        m.connected = True
        m.rpc = AsyncMock()
        unavailable = RpcError(-32601, "RPC error", reason="items_list_unavailable")
        m.rpc.call.side_effect = [RpcError(-32600, "RPC error")]
        with self.assertRaises(RpcError):
            await m.history.transcript(T, None, 30, "messages")
        m.rpc.call.side_effect = [unavailable, {"data": [{"id": "previous"}], "nextCursor": None}]
        with self.assertRaises(RpcError):
            await m.history.transcript(T, None, 30, "messages")
        m.rpc.call.side_effect = unavailable
        with self.assertRaises(RpcError):
            await m.history.transcript(T, "older", 30, "messages")
        state.put_item("turn", {"id": "item", "type": "agentMessage", "text": "Existing fixture"})
        with self.assertRaises(RpcError):
            await m.history.transcript(T, None, 30, "messages")

    async def test_transcript_pages_are_bounded_chronological_and_item_anchored(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        state = m.states[T] = ThreadState(T, metadata())
        state.put_item("turn-2", {"type": "agentMessage", "id": "item-79", "text": "streaming latest"})
        m.connected = True
        m.rpc = AsyncMock()
        raw = [
            {
                "turnId": f"turn-{i // 30}",
                "startedAtMs": i * 1000,
                "item": {
                    "type": "reasoning" if i % 4 == 0 else "agentMessage",
                    "id": f"item-{i}",
                    "text": "fixture",
                },
            }
            for i in reversed(range(80))
        ]

        async def page(method, params):
            self.assertEqual(method, "thread/items/list")
            self.assertEqual(params["threadId"], T)
            self.assertEqual(params["sortDirection"], "desc")
            self.assertLessEqual(params["limit"], 30)
            start = int(params["cursor"] or 0)
            end = min(start + params["limit"], len(raw))
            return {"data": raw[start:end], "nextCursor": str(end) if end < len(raw) else None}

        m.rpc.call.side_effect = page
        recent = await m.history.transcript(T, None)
        self.assertIsNotNone(recent["nextCursor"])
        earlier = await m.history.transcript(T, recent["nextCursor"])
        first_items = [i for t in recent["turns"] for i in t["items"]]
        earlier_items = [i for t in earlier["turns"] for i in t["items"]]
        self.assertEqual(len(first_items), 30)
        self.assertEqual(len(earlier_items), 30)
        self.assertEqual(
            [i["id"] for i in earlier_items + first_items], [f"item-{i}" for i in range(80) if i % 4]
        )
        self.assertEqual(first_items[-1]["text"], "streaming latest")
        # The native cursor may still point at an older, non-displayable item.
        if earlier["nextCursor"]:
            tail = await m.history.transcript(T, earlier["nextCursor"])
            self.assertEqual(tail, {"turns": [], "nextCursor": None})
        with self.assertRaises(KeyError):
            await m.history.transcript(OTHER, None)

    async def test_transcript_byte_budget_keeps_every_item_anchor(self):
        from unittest.mock import AsyncMock
        from codex_rc.domain import TRANSCRIPT_PAGE_BYTES, json_bytes

        m = SessionManager(Path("/unused"), frozenset({T}))
        m.states[T] = ThreadState(T, metadata())
        m.connected = True
        m.rpc = AsyncMock()
        raw = [
            {"turnId": "turn", "item": {"id": str(n), "type": "agentMessage", "text": '测试"\n' * 7000}}
            for n in reversed(range(40))
        ]

        async def page(method, params, **kwargs):
            if method == "thread/turns/list":
                return {"data": []}
            offset = int(params.get("cursor") or 0)
            end = offset + params["limit"]
            return {"data": raw[offset:end], "nextCursor": str(end) if end < len(raw) else None}

        m.rpc.call.side_effect = page
        recent = await m.history.transcript(T, None, 30, "messages")
        older = await m.history.transcript(T, recent["nextCursor"], 30, "messages")
        self.assertLessEqual(json_bytes(recent), TRANSCRIPT_PAGE_BYTES)
        items = older["turns"][0]["items"] + recent["turns"][0]["items"]
        self.assertEqual([item["id"] for item in items], [str(n) for n in range(40)])
        self.assertTrue(all(item["truncatedText"] for item in items))

    async def test_transcript_rejects_nonadvancing_cursor(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        m.states[T] = ThreadState(T, metadata())
        m.connected = True
        m.rpc = AsyncMock()
        m.rpc.call.return_value = {"data": [], "nextCursor": "same"}
        with self.assertRaises(Conflict):
            await m.history.transcript(T, "same")

    async def test_history_rebases_first_page_and_keeps_chronological_order(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        m.states[T] = ThreadState(T, metadata())
        m.connected = True
        m.rpc = AsyncMock()

        def page(ids, cursor):
            return {
                "data": [
                    {
                        "id": i,
                        "status": "completed",
                        "items": [{"type": "agentMessage", "id": i + "-item", "text": i}],
                    }
                    for i in ids
                ],
                "nextCursor": cursor,
            }

        m.rpc.call.side_effect = [page(["c", "b"], "cursor"), page(["b", "a"], "next"), page(["z"], None)]
        result = await m.history.turns_page(T, None)
        self.assertEqual([t["id"] for t in result["turns"]], ["a", "b", "c"])
        self.assertEqual(result["nextCursor"], "next")
        result = await m.history.turns_page(T, "next")
        self.assertEqual([t["id"] for t in result["turns"]], ["z"])
        with self.assertRaises(KeyError):
            await m.history.turns_page(OTHER, None)
        self.assertEqual(len(m.states[T].turns), 0)
        self.assertTrue(
            all(
                call.args[0] == "thread/turns/list" and call.args[1]["threadId"] == T
                for call in m.rpc.call.call_args_list
            )
        )
