"""Read-only conversation history and transcript regression tests."""

import json
import unittest
from unittest.mock import AsyncMock

from codex_rc.domain import TRANSCRIPT_PAGE_BYTES, json_bytes

from codex_rc.sessions import Conflict, SessionManager, ThreadState
from codex_rc.rpc import RpcError
from codex_rc.session_history import completed_duration
from extension_fixtures import FIXTURE_TIME, chat_entries
from test_sessions import T, OTHER, history_pages, metadata


class SessionHistoryTests(unittest.IsolatedAsyncioTestCase):
    def manager(self):
        m = SessionManager(frozenset({T}))
        m.states[T] = ThreadState(T, metadata())
        m.connected = True
        m.rpc = AsyncMock()
        return m

    async def test_text_pages_and_on_demand_turn_activity_are_separate(self):

        m = self.manager()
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

        m.rpc.call.side_effect = history_pages(self, rows)
        messages = await m.history.transcript(T, None, 2)
        self.assertEqual([i["id"] for t in messages["turns"] for i in t["items"]], ["user", "reply"])
        self.assertTrue(messages["turns"][0]["hasActivity"])
        self.assertNotIn("fixture output", json.dumps(messages))
        self.assertNotIn("fixture diff", json.dumps(messages))
        for call in m.rpc.call.await_args_list[1:]:
            self.assertEqual(call.args[0], "thread/items/list")
            self.assertEqual(call.args[1]["turnId"], "turn")
            self.assertEqual(call.args[1]["deferOutput"], {"commandExecution": True, "mcpToolCall": True})
        older = await m.history.transcript(T, messages["nextCursor"], 2)
        self.assertEqual(older["turns"][0]["items"][0]["id"], "older")
        self.assertIsNone(older["nextCursor"])
        # An explicit activity read supersedes the deferred output in the attachment cache.
        command = {**rows[2]["item"], "aggregatedOutput": None, "outputDeferred": True, "startedAtMs": 1234}
        m.states[T].absorb_turn({"id": "turn", "items": [command]})
        m.rpc.call.reset_mock()
        activity = await m.history.turn_activity(T, "turn", None, 2)
        self.assertEqual([i["id"] for i in activity["items"]], ["command", "diff"])
        self.assertEqual(activity["items"][0]["output"], "fixture output")
        self.assertEqual(activity["items"][0]["activityActions"], [{"type": "read", "text": "fixture.py"}])
        self.assertEqual(activity["items"][0]["startedAtMs"], 1234)
        self.assertNotIn("truncatedOutput", activity["items"][0])
        for call in m.rpc.call.await_args_list:
            self.assertEqual(call.args[0], "thread/items/list")
            self.assertEqual(call.args[1]["turnId"], "turn")
            self.assertNotIn("deferOutput", call.args[1])
        with self.assertRaises(KeyError):
            await m.history.turn_activity(OTHER, "turn", None, 2)

    async def test_transcript_preserves_per_item_times_when_live_cache_lacks_them(self):

        m = SessionManager(frozenset({T}))
        s = ThreadState(T, metadata())
        m.states[T] = s
        s.put_item("fixture-turn", {"id": "reply", "type": "agentMessage", "text": "Live fixture"})
        m.connected = True
        m.rpc = AsyncMock()
        m.rpc.call.side_effect = history_pages(self, reversed(chat_entries()))
        data = await m.history.transcript(T, None, 30)
        self.assertEqual(
            m.rpc.call.call_args.args[1]["deferOutput"], {"commandExecution": True, "mcpToolCall": True}
        )
        items = {i["id"]: i for i in data["turns"][0]["items"]}
        self.assertEqual(items["prompt"]["startedAtMs"], FIXTURE_TIME)
        self.assertEqual(items["reply"]["startedAtMs"], FIXTURE_TIME + 1000)
        self.assertEqual(items["reply"]["text"], "Live fixture")
        self.assertNotIn("startedAtMs", items["next"])
        self.assertEqual(items["next"]["completedAtMs"], FIXTURE_TIME + 4000)
        self.assertNotIn("startedAtMs", items["unknown"])

    async def test_live_turn_completion_retains_native_duration_and_timestamp(self):

        m = SessionManager(frozenset({T}))
        state = m.states[T] = ThreadState(T, metadata())
        m.connected = True
        m.rpc = AsyncMock()
        m.rpc.call.side_effect = history_pages(
            self, [{"turnId": "turn", "item": {"type": "agentMessage", "id": "reply", "text": "Fixture"}}]
        )
        state.absorb_turn({"id": "turn", "status": "inProgress", "startedAt": 1000, "items": []})
        running = (await m.history.transcript(T, None))["turns"][0]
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
            done = (await m.history.transcript(T, None))["turns"][0]
            self.assertEqual(done["status"], "completed")
            self.assertEqual(done["completedAt"], 1330)
            self.assertEqual(done["durationMs"], 330250)
        self.assertEqual(
            [call.args[0] for call in m.rpc.call.await_args_list],
            ["thread/turns/list", "thread/items/list"] * 3,
        )
        self.assertIsNone(completed_duration({"status": "completed", "completedAt": 1330}))
        self.assertIsNone(
            completed_duration({"status": "interrupted", "completedAt": 1330, "durationMs": 1000})
        )

    async def test_fresh_thread_history_is_empty_until_first_message(self):

        m = SessionManager(frozenset({T}))
        state = m.states[T] = ThreadState(T, metadata(), attached=True)
        m.connected = True
        m.rpc = AsyncMock()
        materialized = False

        async def call(method, params, **kwargs):
            self.assertEqual(params["threadId"], T)
            if method == "thread/items/list":
                self.assertTrue(params["deferImages"])
                if materialized:
                    self.assertEqual(params["turnId"], "fixture-turn")
                    return {"data": list(reversed(chat_entries())), "nextCursor": None}
                self.assertNotIn("deferOutput", params)
                raise RpcError(-32601, "RPC error", reason="items_list_unavailable")
            self.assertEqual(method, "thread/turns/list")
            self.assertEqual((params["limit"], params["itemsView"]), (1, "notLoaded"))
            if materialized:
                return {"data": [{"id": "fixture-turn", "items": [], "status": "completed"}]}
            raise RpcError(-32600, "RPC error", reason="history_not_materialized")

        m.rpc.call.side_effect = call
        self.assertEqual(await m.history.transcript(T, None, 30), {"turns": [], "nextCursor": None})
        self.assertEqual(m.rpc.call.await_count, 1)
        self.assertEqual(await m.history.last_message_time(T), {"lastMessageAt": None, "lastInputAt": None})
        from codex_rc.history_search import HistorySearch

        search = await HistorySearch(m).page(T, "fixture", None)
        self.assertEqual(search["matches"], [])
        self.assertEqual(search["scanned"], 0)
        self.assertIsNone(search["nextCursor"])
        self.assertTrue(state.attached)
        self.assertEqual(
            [c.args[0] for c in m.rpc.call.await_args_list],
            ["thread/turns/list"] + ["thread/items/list", "thread/turns/list"] * 2,
        )
        materialized = True
        self.assertTrue((await m.history.transcript(T, None, 30))["turns"])
        await m.history.turn_activity(T, "fixture-turn", None, 30)

    async def test_blank_history_fallback_does_not_hide_other_errors_or_nonempty_history(self):

        m = SessionManager(frozenset({T}))
        state = m.states[T] = ThreadState(T, metadata(), attached=True)
        m.connected = True
        m.rpc = AsyncMock()
        unavailable = RpcError(-32601, "RPC error", reason="items_list_unavailable")
        m.rpc.call.side_effect = [RpcError(-32600, "RPC error")]
        with self.assertRaises(RpcError):
            await m.history.transcript(T, None, 30)
        m.rpc.call.side_effect = [unavailable, {"data": [{"id": "previous"}], "nextCursor": None}]
        with self.assertRaises(RpcError):
            await m.history.last_message_time(T)
        self.assertEqual(
            [c.args[0] for c in m.rpc.call.await_args_list[-2:]], ["thread/items/list", "thread/turns/list"]
        )
        scope = await m.read_scope(T)
        m.rpc.call.side_effect = unavailable
        with self.assertRaises(RpcError):
            await m.read_item_page(scope, {"threadId": T, "cursor": "older", "limit": 1})
        self.assertEqual(m.rpc.call.call_args.args[0], "thread/items/list")
        state.put_item("turn", {"id": "item", "type": "agentMessage", "text": "Existing fixture"})
        with self.assertRaises(RpcError):
            await m.read_item_page(scope, {"threadId": T, "limit": 1})
        m.rpc.call.side_effect = RpcError(-32600, "RPC error", reason="history_not_materialized")
        with self.assertRaises(RpcError):
            await m.history.transcript(T, None, 30)

    async def test_transcript_pages_are_bounded_chronological_and_item_anchored(self):

        m = SessionManager(frozenset({T}))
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

        m.rpc.call.side_effect = history_pages(self, raw)
        recent = await m.history.transcript(T, None)
        self.assertIsNotNone(recent["nextCursor"])
        self.assertTrue(recent["prefetchOlder"])
        self.assertEqual([t["id"] for t in recent["turns"]], ["turn-2"])
        earlier = await m.history.transcript(T, recent["nextCursor"])
        self.assertEqual([t["id"] for t in earlier["turns"]], ["turn-0", "turn-1"])
        self.assertTrue(earlier["nextCursor"])
        oldest = await m.history.transcript(T, earlier["nextCursor"])
        first_items = [i for t in recent["turns"] for i in t["items"]]
        earlier_items = [i for t in earlier["turns"] for i in t["items"]]
        oldest_items = [i for t in oldest["turns"] for i in t["items"]]
        self.assertEqual(len(first_items), 15)
        self.assertEqual(len(earlier_items), 30)
        self.assertEqual(len(oldest_items), 15)
        self.assertEqual(
            [i["id"] for i in oldest_items + earlier_items + first_items],
            [f"item-{i}" for i in range(80) if i % 4],
        )
        self.assertEqual(first_items[-1]["text"], "streaming latest")
        # The native cursor may still point at an older, non-displayable item.
        if oldest["nextCursor"]:
            tail = await m.history.transcript(T, oldest["nextCursor"])
            self.assertEqual(tail, {"turns": [], "nextCursor": None})
        with self.assertRaises(KeyError):
            await m.history.transcript(OTHER, None)

    async def test_transcript_byte_budget_keeps_every_item_anchor(self):

        m = self.manager()
        raw = [
            {"turnId": "turn", "item": {"id": str(n), "type": "agentMessage", "text": '测试"\n' * 7000}}
            for n in reversed(range(40))
        ]

        m.rpc.call.side_effect = history_pages(self, raw)
        recent = await m.history.transcript(T, None, 30)
        self.assertTrue(recent["nextCursor"])
        self.assertFalse(recent.get("prefetchOlder"))
        older = await m.history.transcript(T, recent["nextCursor"], 30)
        self.assertLessEqual(json_bytes(recent), TRANSCRIPT_PAGE_BYTES)
        self.assertLessEqual(json_bytes(older), TRANSCRIPT_PAGE_BYTES)
        self.assertIsNone(older["nextCursor"])
        items = older["turns"][0]["items"] + recent["turns"][0]["items"]
        self.assertEqual([item["id"] for item in items], [str(n) for n in range(40)])
        self.assertTrue(all(item["truncatedText"] for item in items))

    async def test_native_byte_limit_keeps_the_whole_page_and_resumes_before_older_turns(self):
        m = self.manager()
        large = "🙂" * 135_000
        rows = [
            {
                "turnId": "large",
                "item": {"id": str(i), "type": "agentMessage", "text": large if i >= 5 else "small"},
            }
            for i in reversed(range(9))
        ]
        rows.append({"turnId": "old", "item": {"id": "earlier", "type": "agentMessage", "text": "old"}})
        self.assertGreater(json_bytes(rows[:4]), 2 * 1024 * 1024)
        timing = {"startedAt": 10, "completedAt": 20, "durationMs": 9001}
        m.rpc.call.side_effect = history_pages(self, rows, timing=timing)
        first = await m.history.transcript(T, None)
        self.assertEqual(m.rpc.call.await_count, 2)
        self.assertEqual(m.rpc.call.call_args.args[1]["limit"], 4)
        self.assertFalse(first.get("prefetchOlder"))
        self.assertTrue(first["nextCursor"])
        self.assertLessEqual(json_bytes(first), TRANSCRIPT_PAGE_BYTES)
        newest = first["turns"][0]["items"]
        self.assertEqual([i["id"] for i in newest], ["5", "6", "7", "8"])
        self.assertTrue(all(i["truncatedText"] for i in newest))
        second = await m.history.transcript(T, first["nextCursor"])
        self.assertTrue(second["nextCursor"])
        self.assertEqual([turn["id"] for turn in second["turns"]], ["large"])
        self.assertEqual(second["turns"][0]["durationMs"], 9001)
        self.assertEqual([i["id"] for i in second["turns"][0]["items"]], ["0", "1", "2", "3", "4"])
        last = await m.history.transcript(T, second["nextCursor"])
        self.assertIsNone(last["nextCursor"])
        self.assertEqual([turn["id"] for turn in last["turns"]], ["old"])

    async def test_partial_turn_rechecks_metadata_after_new_turn_without_exposing_body_in_cursor(self):
        m = self.manager()
        rows = [
            {"turnId": "expected", "item": {"id": str(i), "type": "agentMessage", "text": "fixture body"}}
            for i in reversed(range(3))
        ]
        failure = {
            "status": "failed",
            "startedAt": 100,
            "completedAt": 120,
            "error": {"message": "fixture failure"},
        }
        m.rpc.call.side_effect = history_pages(self, rows, timing=failure)
        first = await m.history.transcript(T, None, 2)
        self.assertEqual(first["turns"][0]["failureMessage"], "fixture failure")
        cursor = first["nextCursor"]
        self.assertTrue(cursor)
        self.assertNotIn("fixture failure", cursor)
        self.assertNotIn("fixture body", cursor)
        self.assertFalse(m.states[T].turns)
        m.rpc.call.reset_mock()
        added = {"turnId": "newest", "item": {"id": "new", "type": "agentMessage", "text": "new"}}
        m.rpc.call.side_effect = history_pages(self, [added, *rows], timing=failure)
        second = await m.history.transcript(T, cursor, 2)
        self.assertIsNone(second["nextCursor"])
        self.assertEqual(
            [call.args[0] for call in m.rpc.call.await_args_list],
            ["thread/turns/list", "thread/turns/list", "thread/items/list"],
        )
        self.assertEqual(m.rpc.call.call_args.args[1]["turnId"], "expected")
        self.assertEqual(m.rpc.call.call_args.args[1]["cursor"], "items:expected:2")
        (turn,) = second["turns"]
        self.assertEqual(turn["id"], "expected")
        self.assertEqual([i["id"] for i in turn["items"]], ["0"])
        self.assertEqual((turn["status"], turn["startedAt"], turn["completedAt"]), ("failed", 100, 120))
        self.assertEqual(turn["failureMessage"], "fixture failure")
        # If the original turn disappeared, the native item position must never be applied elsewhere.
        m.rpc.call.reset_mock()
        m.rpc.call.side_effect = history_pages(self, [added])
        with self.assertRaises(Conflict):
            await m.history.transcript(T, cursor, 2)
        self.assertEqual([c.args[0] for c in m.rpc.call.await_args_list], ["thread/turns/list"])

    async def test_each_older_request_reads_no_more_than_two_turns_and_keeps_identical_item_ids(self):
        m = self.manager()
        m.rpc.call.side_effect = history_pages(
            self,
            [
                {"turnId": str(i), "item": {"id": "same", "type": "agentMessage", "text": str(i)}}
                for i in reversed(range(6))
            ],
        )
        cursor = None
        for expected in [["5"], ["3", "4"], ["1", "2"], ["0"]]:
            page = await m.history.transcript(T, cursor)
            self.assertEqual([turn["id"] for turn in page["turns"]], expected)
            self.assertEqual([turn["items"][0]["text"] for turn in page["turns"]], expected)
            cursor = page["nextCursor"]
            self.assertEqual(bool(cursor), expected != ["0"])

    async def test_wrong_turn_is_rejected_before_display(self):
        m = self.manager()
        m.rpc.call.side_effect = [
            {"data": [{"id": "expected", "items": []}]},
            {"data": [{"turnId": "other", "item": {"id": "msg", "type": "agentMessage", "text": "wrong"}}]},
        ]
        with self.assertRaises(Conflict):
            await m.history.transcript(T, None)
        self.assertFalse(m.states[T].turns)

    async def test_transcript_rejects_nonadvancing_cursor(self):

        m = self.manager()
        with self.assertRaises(Conflict):
            await m.history.transcript(T, "same")
        m.rpc.call.assert_not_awaited()
        turn = {"data": [{"id": "turn", "items": []}], "nextCursor": "same"}
        m.rpc.call.side_effect = [turn, {"data": []}, turn]
        first = await m.history.transcript(T, None)
        self.assertTrue(first["nextCursor"])
        with self.assertRaises(Conflict):
            await m.history.transcript(T, first["nextCursor"])
        self.assertEqual(m.rpc.call.call_args.args[1]["cursor"], "same")
        repeated = {"data": [], "nextCursor": "repeat-item"}
        m.rpc.call.side_effect = [turn, repeated, repeated]
        with self.assertRaises(Conflict):
            await m.history.transcript(T, None)
        self.assertEqual(m.rpc.call.call_args.args[1]["cursor"], "repeat-item")

    async def test_transcript_deduplicates_repeated_anchor_and_keeps_chronological_order(self):

        m = self.manager()

        async def page(method, params, **kwargs):
            if method == "thread/turns/list":
                self.assertEqual(params["itemsView"], "notLoaded")
                self.assertEqual(params["limit"], 1)
                return {"data": [{"id": "turn", "items": []}]}
            self.assertEqual(method, "thread/items/list")
            self.assertEqual(params["turnId"], "turn")
            ids, cursor = {
                None: (["c", "b"], "cursor"),
                "cursor": (["b", "a"], "next"),
                "next": (["z"], None),
            }[params["cursor"]]
            return {
                "data": [
                    {
                        "turnId": "turn",
                        "item": {"type": "agentMessage", "id": i + "-item", "text": i},
                    }
                    for i in ids
                ],
                "nextCursor": cursor,
            }

        m.rpc.call.side_effect = page
        result = await m.history.transcript(T, None, 4)
        self.assertEqual([t["id"] for t in result["turns"]], ["turn"])
        self.assertEqual(
            [i["id"] for i in result["turns"][0]["items"]], ["z-item", "a-item", "b-item", "c-item"]
        )
        self.assertIsNone(result["nextCursor"])
        with self.assertRaises(KeyError):
            await m.history.transcript(OTHER, None)
        self.assertEqual(len(m.states[T].turns), 0)
        self.assertTrue(
            all(
                call.args[0] in {"thread/items/list", "thread/turns/list"} and call.args[1]["threadId"] == T
                for call in m.rpc.call.call_args_list
            )
        )
