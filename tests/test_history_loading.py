"""Bounded, read-only subscription hydration with live events on an independent stream."""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, Mock

from codex_rc.async_questions import END, START, question_identity
from codex_rc.domain import Conflict, ThreadState
from codex_rc.history_loading import HISTORY_BYTES, HistoryBudget
from codex_rc.rpc import RpcError
from codex_rc.sessions import SessionManager
from test_async_questions import question, response
from test_sessions import APPROVAL, T, metadata


def turn(ident, status="completed"):
    return {"id": ident, "status": status, "items": [], "itemsView": "notLoaded"}


def item(turn_id, value, **extra):
    return {"turnId": turn_id, "item": value, **extra}


def reply(ident, text):
    return {"id": ident, "type": "agentMessage", "text": text}


class StagedAttachmentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.m = SessionManager(frozenset({T}))
        self.m.connected = self.m.synchronized = True
        self.m.verified.add(T)
        self.state = self.m.states[T] = ThreadState(T, metadata())
        self.rpc = self.m.rpc = AsyncMock()
        self.resume = {
            "thread": metadata(),
            "initialTurnsPage": {"data": [turn("latest")], "nextCursor": "older"},
        }
        self.rpc.request.return_value = self.resume, 1

    async def test_subscribe_one_then_two_and_keep_native_timings_questions_and_replies(self):
        events = []
        answer = (
            START
            + json.dumps(
                [{"questionItemId": question_identity("answered", 0), "question": "Select", "answer": "A"}]
            )
            + END
        )

        async def read(method, params):
            if method == "thread/turns/list":
                events.append("metadata")
                self.assertEqual(params["cursor"], "older")
                self.assertEqual(params["limit"], 2)
                self.assertEqual(params["itemsView"], "notLoaded")
                return {"data": [turn("prior"), turn("earliest")], "nextCursor": "manual"}
            self.assertEqual(method, "thread/items/list")
            self.assertEqual(params["threadId"], T)
            self.assertEqual(params["sortDirection"], "desc")
            self.assertIs(params["deferImages"], True)
            self.assertEqual(params["deferOutput"], {"commandExecution": True, "mcpToolCall": True})
            key = params["turnId"]
            events.append(key)
            if key == "latest":
                self.assertEqual(params["limit"], 4)
                return {
                    "data": [
                        item(key, reply("reply", "done"), completedAtMs=6000),
                        item(key, response(answer), startedAtMs=5000),
                    ]
                }
            if key == "prior":
                return {"data": [item(key, question("pending")), item(key, question("answered"))]}
            return {"data": [item(key, question("too-old"))]}

        self.rpc.call.side_effect = read
        await self.m.attach(self.state)
        self.rpc.request.assert_awaited_once_with(
            "thread/resume",
            {
                "threadId": T,
                "excludeTurns": True,
                "initialTurnsPage": {"limit": 1, "itemsView": "notLoaded", "sortDirection": "desc"},
            },
        )
        self.assertEqual(events, ["latest", "metadata", "prior", "earliest"])
        self.assertEqual(list(self.state.turns), ["earliest", "prior", "latest"])
        self.assertEqual(self.state.summary()["lastMessageAt"], 6.0)
        self.assertEqual(self.state.summary()["lastInputAt"], 5.0)
        self.assertEqual([q.item_id for q in self.state.async_pending.values()], ["pending"])
        self.assertEqual([i["id"] for i in self.state.turns["latest"]["items"]], ["fixture-user", "reply"])

    async def test_missing_page_fallback_stays_light_and_exhausted_bytes_stop_early(self):
        self.rpc.request.side_effect = [
            ({"thread": metadata()}, 1),
            (self.resume["initialTurnsPage"], 2),
        ]
        text = '历🙂"\n' * (HISTORY_BYTES // 9)
        self.rpc.call.return_value = {
            "data": [item("latest", reply("reply", text))],
            "nextCursor": "unfinished",
        }
        await self.m.attach(self.state)
        self.assertEqual(
            self.rpc.request.await_args_list[-1].args,
            (
                "thread/turns/list",
                {"threadId": T, "limit": 1, "sortDirection": "desc", "itemsView": "notLoaded"},
            ),
        )
        self.rpc.call.assert_awaited_once()
        self.assertTrue(self.state.attached)
        self.assertTrue(self.state.turns["latest"]["truncatedItems"])
        self.assertTrue(self.state.turns["latest"]["items"][0]["truncatedText"])

    async def test_sparse_or_stalled_item_pagination_never_replays_resume(self):
        self.rpc.call.return_value = {
            "data": [item("latest", reply("reply", "once"))],
            "nextCursor": "unchanged",
        }
        await self.m.attach(self.state)
        self.assertTrue(self.state.attached)
        self.assertTrue(self.state.turns["latest"]["truncatedItems"])
        self.assertEqual([i["id"] for i in self.state.turns["latest"]["items"]], ["reply"])
        self.assertEqual(self.rpc.call.await_count, 2)
        self.rpc.request.assert_awaited_once()

    async def test_slow_history_cannot_drop_blocking_requests_or_pre_resume_items(self):
        self.resume["initialTurnsPage"]["data"][0]["status"] = "inProgress"

        async def resume(method, params):
            self.m.event(
                {
                    "method": "item/completed",
                    "params": {
                        "threadId": T,
                        "turnId": "latest",
                        "item": question("live"),
                    },
                },
                1,
            )
            self.m.event({"method": APPROVAL, "id": 42, "params": {"threadId": T, "turnId": "latest"}}, 2)
            return self.resume, 3

        async def stall(method, params):
            await asyncio.Event().wait()

        self.rpc.request.side_effect = resume
        self.rpc.call.side_effect = stall
        await asyncio.wait_for(self.m.attach(self.state, history_seconds=0.03), 1)
        self.assertTrue(self.state.attached)
        self.assertEqual(self.state.active_turn, "latest")
        self.assertEqual([r.request_id for r in self.state.pending.values()], [42])
        self.assertEqual([q.item_id for q in self.state.async_pending.values()], ["live"])
        self.assertEqual(self.m.observations["partialHistory"], 1)
        self.assertTrue(self.m.connected)
        self.rpc.request.assert_awaited_once()
        self.rpc.respond.assert_not_called()

    async def test_late_item_updates_survive_previous_turn_fetch_and_approval_resolution(self):
        self.resume["initialTurnsPage"]["data"][0]["status"] = "inProgress"
        event = {"threadId": T, "turnId": "latest", "itemId": "reply"}

        async def read(method, params):
            if method == "thread/turns/list":
                self.m.event(
                    {"method": "item/agentMessage/delta", "params": {**event, "delta": " continued"}}, 3
                )
                self.m.event(
                    {"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}}, 4
                )
                return {"data": [turn("previous")]}
            if params["turnId"] == "latest":
                self.m.event({"method": APPROVAL, "params": event, "id": 42}, 2)
                return {"data": [item("latest", reply("reply", "stream"))]}
            return {"data": []}

        self.rpc.call.side_effect = read
        await self.m.attach(self.state)
        self.assertEqual(self.state.turns["latest"]["items"][0]["text"], "stream continued")
        self.assertFalse(self.state.pending)
        self.rpc.respond.assert_not_called()

    async def test_partial_read_fails_locally_without_retrying_restore_or_replaying_write(self):
        self.rpc.call.side_effect = RpcError(-1, "fixture", reason="history_too_large")
        dispatch = Mock()

        async def resume(method, params, **kwargs):
            kwargs["before_send"]()
            return self.resume, 1

        self.rpc.request.side_effect = resume
        await self.m.attach(self.state, strict=True, before_send=dispatch)
        dispatch.assert_called_once()
        self.rpc.request.assert_awaited_once()
        self.assertTrue(self.state.attached)
        self.assertEqual(list(self.state.turns), ["latest"])
        self.assertTrue(self.state.turns["latest"]["truncatedItems"])
        self.assertTrue(self.m.connected)

    async def test_revoke_while_reading_never_fetches_next_page_or_publishes_stale_history(self):
        async def revoke(method, params):
            self.m.remove_thread(T, deleted=False)
            return {"data": [item("latest", reply("stale", "stale"))], "nextCursor": "later"}

        self.rpc.call.side_effect = revoke
        with self.assertRaises(Conflict):
            await self.m.attach(self.state)
        self.rpc.call.assert_awaited_once()
        self.assertFalse(self.state.attached)
        self.assertEqual(self.state.turns, {})

    def test_adaptive_batch_tracks_actual_utf8_and_json_escapes(self):
        budget = HistoryBudget()
        page = {"data": [{"text": "汉🙂\n" * 20000}]}
        budget.consume(page)
        self.assertEqual(budget.batch, 1)
        self.assertEqual(
            budget.remaining,
            HISTORY_BYTES - len(json.dumps(page, separators=(",", ":"), ensure_ascii=False).encode()),
        )
        budget.consume({"data": [{"text": "small"}]})
        self.assertEqual(budget.batch, 16)
