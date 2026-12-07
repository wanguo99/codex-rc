from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from websockets.asyncio.server import unix_serve

from codex_rc.sessions import QUESTION, PERMISSION, Conflict, Pending, SessionManager, ThreadState
from codex_rc.rpc import RpcError
from extension_fixtures import FIXTURE_TIME, chat_entries

T = "test-thread"
OTHER = "other-thread"
APPROVAL = "item/commandExecution/requestApproval"


def metadata(ident=T, status=None):
    return {
        "id": ident,
        "name": "Test",
        "cwd": "/workspace/test",
        "source": "cli",
        "status": status or {"type": "idle"},
        "canAcceptDirectInput": True,
        "updatedAt": 1,
    }


class StateTests(unittest.TestCase):
    def test_active_turn_start_timestamp_is_native_and_clears_on_completion(self):
        state = ThreadState(T, metadata(status={"type": "active", "activeFlags": []}))
        state.apply(
            {
                "method": "turn/started",
                "params": {
                    "threadId": T,
                    "turn": {
                        "id": "fixture-active",
                        "status": "inProgress",
                        "startedAt": 12345,
                        "items": [],
                    },
                },
            }
        )
        self.assertEqual(state.summary()["activeTurnStartedAt"], 12345)
        state.apply(
            {
                "method": "turn/completed",
                "params": {
                    "threadId": T,
                    "turn": {
                        "id": "fixture-active",
                        "status": "completed",
                        "startedAt": 12345,
                        "items": [],
                    },
                },
            }
        )
        self.assertIsNone(state.summary()["activeTurnStartedAt"])

    def test_rpc_error_projection_recognizes_only_known_blank_history_errors(self):
        ident = "00000000-0000-4000-8000-000000000000"
        error = RpcError.from_wire(
            {
                "code": -32600,
                "message": f"thread {ident} is not materialized yet; "
                "thread/turns/list is unavailable before first user message",
            }
        )
        self.assertEqual(error.reason, "history_not_materialized")
        self.assertNotIn(ident, str(error))
        unsupported = RpcError.from_wire(
            {"code": -32601, "message": "thread/items/list is not supported yet"}
        )
        self.assertEqual(unsupported.reason, "items_list_unavailable")
        unrelated = RpcError.from_wire({"code": -32600, "message": "Invalid request: private fixture"})
        self.assertIsNone(unrelated.reason)
        self.assertEqual(str(unrelated), "RPC error")

    def test_latest_message_time_ignores_tool_and_metadata_activity(self):
        s = ThreadState(T, metadata())
        s.put_item(
            "turn",
            {
                "id": "user",
                "type": "userMessage",
                "text": "Hello",
                "startedAtMs": 10001,
                "completedAtMs": 10002,
            },
        )
        self.assertEqual(s.summary()["lastMessageAt"], 10.001)
        s.put_item("turn", {"id": "reply", "type": "agentMessage", "text": "Reply", "startedAtMs": 20001})
        self.assertEqual(s.summary()["lastMessageAt"], 20.001)
        s.put_item("turn", {"id": "reply", "type": "agentMessage", "text": "Reply", "completedAtMs": 21001})
        s.put_item(
            "turn", {"id": "tool", "type": "commandExecution", "text": "fixture", "completedAtMs": 90000}
        )
        s.metadata["updatedAt"] = 100
        self.assertEqual(s.summary()["lastMessageAt"], 21.001)
        self.assertEqual(s.summary()["lastInputAt"], 10.001)
        s.put_item("turn", {"id": "next", "type": "agentMessage", "text": "Unknown time"})
        self.assertIsNone(s.summary()["lastMessageAt"])

    def test_individual_item_times_survive_live_delta_and_late_start(self):
        s = ThreadState(T, metadata())
        for entry in chat_entries()[:2]:
            s.apply(
                {"method": "item/started", "params": {k: v for k, v in entry.items() if k != "completedAtMs"}}
            )
        s.apply(
            {
                "method": "item/agentMessage/delta",
                "params": {"turnId": "fixture-turn", "itemId": "reply", "delta": "more"},
            }
        )
        s.apply(
            {
                "method": "item/completed",
                "params": {
                    "turnId": "fixture-turn",
                    "item": {"id": "reply", "type": "agentMessage", "text": "Final"},
                    "completedAtMs": FIXTURE_TIME + 2500,
                },
            }
        )
        s.apply(
            {
                "method": "item/started",
                "params": {
                    "turnId": "fixture-turn",
                    "item": {"id": "reply", "type": "agentMessage", "text": ""},
                    "startedAtMs": FIXTURE_TIME + 1000,
                },
            }
        )
        s.apply(
            {
                "method": "item/agentMessage/delta",
                "params": {"turnId": "fixture-turn", "itemId": "reply", "delta": " stale"},
            }
        )
        prompt, reply = s.turns["fixture-turn"]["items"]
        self.assertEqual(prompt["startedAtMs"], FIXTURE_TIME)
        self.assertEqual(reply["startedAtMs"], FIXTURE_TIME + 1000)
        self.assertEqual(reply["completedAtMs"], FIXTURE_TIME + 2500)
        self.assertEqual(reply["text"], "Final")
        s.hydrate(
            {
                "data": [
                    {
                        "id": "fixture-turn",
                        "items": [{"id": "reply", "type": "agentMessage", "text": "Final"}],
                    }
                ]
            }
        )
        self.assertEqual(s.turns["fixture-turn"]["items"][0]["startedAtMs"], FIXTURE_TIME + 1000)

    def test_message_view_omits_activity_payload_without_losing_interactions(self):
        s = ThreadState(T, metadata())
        s.absorb_turn(
            {
                "id": "turn",
                "status": "inProgress",
                "items": [
                    {"type": "agentMessage", "id": "message", "text": "Fixture reply"},
                    {
                        "type": "commandExecution",
                        "id": "command",
                        "command": "fixture command",
                        "aggregatedOutput": "fixture output",
                    },
                    {
                        "type": "fileChange",
                        "id": "change",
                        "changes": [{"path": "fixture.py", "diff": "fixture diff"}],
                    },
                ],
            }
        )
        s.pending["request"] = Pending(
            "request", 1, APPROVAL, {"turnId": "turn", "command": "pending fixture"}
        )
        data = s.detail(30, True)
        self.assertEqual([i["id"] for i in data["turns"][0]["items"]], ["message"])
        self.assertTrue(data["turns"][0]["hasActivity"])
        self.assertEqual(len(data["pending"]), 1)
        self.assertNotIn("fixture output", json.dumps(data))
        self.assertNotIn("fixture diff", json.dumps(data))
        self.assertEqual(len(s.turns["turn"]["items"]), 3)

    def test_recent_detail_counts_items_across_turns_without_mutating_cache(self):
        s = ThreadState(T, metadata())
        for n in range(3):
            s.absorb_turn(
                {
                    "id": str(n),
                    "status": "completed",
                    "items": [
                        {"type": "agentMessage", "id": f"{n}-{i}", "text": "fixture"} for i in range(20)
                    ],
                }
            )
        s.pending["request"] = Pending("request", 1, APPROVAL, {"turnId": "0"})
        d = s.detail(30)
        self.assertEqual([t["id"] for t in d["turns"]], ["1", "2"])
        self.assertEqual([len(t["items"]) for t in d["turns"]], [10, 20])
        self.assertEqual(d["turns"][0]["items"][0]["id"], "1-10")
        self.assertEqual(len(d["pending"]), 1)
        self.assertEqual(sum(len(t["items"]) for t in s.detail()["turns"]), 60)

    def test_pending_kept_until_resolved_and_scoped(self):
        m = SessionManager(Path("/unused"), frozenset({T}))
        m.states[T] = ThreadState(T, metadata())
        m.event(
            {
                "id": 42,
                "method": APPROVAL,
                "params": {
                    "threadId": T,
                    "availableDecisions": ["accept", "decline"],
                    "command": "example",
                    "cwd": "/workspace/test",
                },
            },
            1,
        )
        m.event({"id": 42, "method": APPROVAL, "params": {"threadId": T}}, 2)
        m.event({"id": 13, "method": APPROVAL, "params": {"threadId": OTHER}}, 3)
        s = m.states[T]
        self.assertEqual(len(s.pending), 1)
        self.assertTrue(s.summary()["needsAttention"])
        req = next(iter(s.pending.values()))
        self.assertEqual(s.summary()["pendingKeys"], [req.key])
        self.assertEqual(req.response("accept", None), {"decision": "accept"})
        with self.assertRaises(Conflict):
            req.response("acceptForSession", None)
        req.submitted = True
        self.assertEqual(s.summary()["pendingKeys"], [])
        self.assertTrue(s.summary()["needsAttention"])
        with self.assertRaises(Conflict):
            req.response("accept", None)
        m.event({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}}, 4)
        self.assertFalse(s.summary()["needsAttention"])
        self.assertNotIn(OTHER, m.states)

    def test_question_validation_and_permissions(self):
        req = Pending(
            "k", "p", QUESTION, {"questions": [{"id": "q", "options": [{"label": "A"}, {"label": "B"}]}]}
        )
        self.assertEqual(req.response(None, {"q": ["B"]}), {"answers": {"q": {"answers": ["B"]}}})
        for answer in ({"q": ["C"]}, {}, {"q": ["A", "B"]}, {"q": [""]}):
            with self.assertRaises(Conflict):
                req.response(None, answer)
        grant = Pending("p", 1, PERMISSION, {"permissions": {"network": {"enabled": True}}})
        self.assertEqual(
            grant.response("accept", None), {"permissions": {"network": {"enabled": True}}, "scope": "turn"}
        )
        self.assertEqual(grant.response("decline", None), {"permissions": {}, "scope": "turn"})

    def test_snapshot_and_delta_and_completion(self):
        s = ThreadState(T, metadata())
        s.hydrate(
            {
                "data": [
                    {
                        "id": "turn",
                        "status": "inProgress",
                        "items": [{"id": "item", "type": "agentMessage", "text": "Hello"}],
                    }
                ]
            }
        )
        s.apply(
            {
                "method": "item/agentMessage/delta",
                "params": {"turnId": "turn", "itemId": "item", "delta": " world"},
            }
        )
        self.assertEqual(s.turns["turn"]["items"][0]["text"], "Hello world")
        s.apply(
            {
                "method": "item/completed",
                "params": {"turnId": "turn", "item": {"id": "item", "type": "agentMessage", "text": "Final"}},
            }
        )
        s.apply(
            {
                "method": "turn/completed",
                "params": {"turn": {"id": "turn", "status": "completed", "items": []}},
            }
        )
        self.assertEqual(s.turns["turn"]["items"][0]["text"], "Final")
        self.assertIsNone(s.active_turn)

    def test_status_flag_without_request(self):
        s = ThreadState(T, metadata(status={"type": "active", "activeFlags": ["waitingOnApproval"]}))
        self.assertTrue(s.summary()["needsAttention"])
        self.assertEqual(s.summary()["pendingCount"], 0)

    def test_preview_and_unread_marker_track_agent_messages(self):
        s = ThreadState(T, metadata())
        s.hydrate(
            {
                "data": [
                    {
                        "id": "turn",
                        "status": "inProgress",
                        "startedAt": 10,
                        "items": [{"type": "agentMessage", "id": "message", "text": "Initial"}],
                    }
                ]
            }
        )
        first = s.summary()
        self.assertEqual(first["lastMessage"], {"role": "agent", "preview": "Initial"})
        self.assertEqual(len(first["lastAgentVersion"]), 24)
        s.apply(
            {
                "method": "item/agentMessage/delta",
                "params": {"turnId": "turn", "itemId": "message", "delta": " update"},
            }
        )
        self.assertNotEqual(s.summary()["lastAgentVersion"], first["lastAgentVersion"])
        s.put_item("turn", {"id": "user", "type": "userMessage", "text": "Follow-up"})
        self.assertEqual(s.summary()["lastMessage"]["role"], "user")
        self.assertEqual(s.summary()["updatedAt"], 10)

    def test_input_recency_ignores_agent_output_metadata_and_read_state(self):
        m = SessionManager(Path("/unused"))
        older = m.states[T] = ThreadState(T, metadata())
        newer = m.states[OTHER] = ThreadState(OTHER, metadata(OTHER))
        older.absorb_turn(
            {
                "id": "turn",
                "status": "inProgress",
                "startedAt": 10,
                "items": [
                    {"id": "original", "type": "userMessage", "content": [{"type": "text", "text": "First"}]}
                ],
            }
        )
        newer.put_item("turn", {"id": "user", "type": "userMessage", "text": "Second", "startedAtMs": 20000})

        def order():
            return [t["id"] for t in m.state()["threads"]]

        self.assertEqual(order(), [OTHER, T])
        older.metadata["updatedAt"] = 99
        older.absorb_turn({"id": "turn", "status": "completed", "completedAt": 100, "items": []})
        older.apply(
            {
                "method": "item/agentMessage/delta",
                "params": {"turnId": "turn", "itemId": "reply", "delta": "more"},
            }
        )
        self.assertEqual(older.summary()["lastInputAt"], 10)
        self.assertEqual(order(), [OTHER, T])
        older.apply(
            {
                "method": "item/started",
                "params": {
                    "turnId": "turn",
                    "startedAtMs": 30001,
                    "item": {
                        "id": "steer",
                        "type": "userMessage",
                        "clientId": "fixture-op",
                        "content": [{"type": "text", "text": "Follow up"}],
                    },
                },
            }
        )
        self.assertEqual(older.summary()["lastInputAt"], 30.001)
        self.assertEqual(older.turns["turn"]["items"][-1]["clientId"], "fixture-op")
        self.assertEqual(order(), [T, OTHER])
        older.hydrate({"data": []})
        self.assertEqual(older.summary()["lastInputAt"], 30.001)
        newer.pending["key"] = Pending("key", 10, QUESTION, {"questions": []})
        self.assertEqual(order(), [OTHER, T])
        newer.pending.clear()
        self.assertEqual(order(), [T, OTHER])

    def test_quick_pending_includes_file_change_context_without_history(self):
        s = ThreadState(T, metadata())
        item = {
            "id": "file",
            "type": "fileChange",
            "changes": [
                {
                    "path": "example.py",
                    "kind": {"type": "update", "move_path": "renamed.py"},
                    "diff": "+example",
                },
                {"path": "empty.txt", "kind": {"type": "add"}, "diff": ""},
            ],
        }
        s.apply({"method": "item/started", "params": {"turnId": "turn", "item": item}})
        s.apply(
            {
                "id": 7,
                "method": "item/fileChange/requestApproval",
                "params": {"threadId": T, "turnId": "turn", "itemId": "file"},
            }
        )
        public = s.public_pending()[0]
        self.assertEqual(public["fileChanges"], "修改 example.py → renamed.py\n新增 empty.txt")
        self.assertIn("+example", public["diff"])
        self.assertIn("accept", public["options"])
        self.assertNotIn("contextIncomplete", public)

    def test_full_long_approval_independent_of_chat_preview(self):
        s = ThreadState(T, metadata())
        command = "printf fixture\n" * 2000
        req = Pending(
            "key",
            1,
            APPROVAL,
            {
                "command": command,
                "cwd": "/fixture",
                "reason": "fixture reason " * 400,
                "availableDecisions": ["accept", "decline"],
            },
        )
        s.pending[req.key] = req
        public = s.public_pending()[0]
        self.assertEqual(public["command"], command)
        self.assertEqual(public["reason"], req.params["reason"])
        self.assertEqual(req.response("accept", None), {"decision": "accept"})
        self.assertNotIn("contextIncomplete", public)

    def test_approval_context_regular_item_only(self):
        s = ThreadState(T, metadata())
        item = {"id": "item", "type": "commandExecution", "command": "printf fixture", "cwd": "/fixture"}
        s.apply({"method": "item/started", "params": {"turnId": "turn", "item": item}})
        params = {"threadId": T, "turnId": "turn", "itemId": "item", "command": "printf fixture"}
        for index, (extra, allowed) in enumerate(
            [
                ({}, True),
                ({"command": None}, False),
                ({"command": "different"}, False),
                ({"approvalId": "callback"}, False),
                ({"kind": "writeStdin"}, False),
                ({"kind": "humanCommand"}, False),
                ({"turnId": "other"}, False),
                ({"kind": "unknown"}, False),
            ]
        ):
            with self.subTest(extra=extra):
                s.apply({"id": index, "method": APPROVAL, "params": params | extra})
                req = list(s.pending.values())[-1]
                self.assertEqual("accept" in req.public()["options"], allowed)
                if allowed:
                    self.assertEqual(req.public()["cwd"], "/fixture")
                    self.assertEqual(req.response("accept", None), {"decision": "accept"})
                else:
                    with self.assertRaises(Conflict):
                        req.response("accept", None)
        # A subsequent wrong-type item may not turn the matching ID into usable context.
        s.apply(
            {
                "method": "item/started",
                "params": {
                    "turnId": "turn",
                    "item": {"id": "item", "type": "agentMessage", "text": "fixture"},
                },
            }
        )
        self.assertNotIn("accept", list(s.pending.values())[0].public()["options"])

    def test_network_prompt_has_its_own_context(self):
        p = Pending(
            "key",
            1,
            APPROVAL,
            {
                "networkApprovalContext": {"host": "example.invalid", "protocol": "https"},
                "availableDecisions": ["accept", "acceptForSession", "decline"],
            },
        )
        self.assertEqual(p.public()["title"], "网络访问审批")
        self.assertEqual(p.public()["options"], ["accept", "decline"])
        self.assertEqual(p.response("accept", None), {"decision": "accept"})
        for bad in (
            {},
            {"host": "example.invalid"},
            {"host": "", "protocol": "https"},
            {"host": "example.invalid", "protocol": "unknown"},
        ):
            p.params["networkApprovalContext"] = bad
            self.assertEqual(p.public()["options"], ["decline"])
            with self.assertRaises(Conflict):
                p.response("accept", None)

    def test_file_approval_large_diff_and_late_item(self):
        s = ThreadState(T, metadata())
        s.apply(
            {
                "id": 2,
                "method": "item/fileChange/requestApproval",
                "params": {"threadId": T, "turnId": "turn", "itemId": "file"},
            }
        )
        req = next(iter(s.pending.values()))
        self.assertNotIn("accept", req.public()["options"])
        diff = "+fixture\n" * 5000
        item = {
            "type": "fileChange",
            "id": "file",
            "changes": [{"path": "fixture.txt", "diff": diff, "kind": {"type": "add"}}],
        }
        s.apply({"method": "item/started", "params": {"turnId": "turn", "item": item}})
        self.assertTrue(s.turns["turn"]["items"][0]["truncatedOutput"])
        self.assertTrue(req.public()["diff"].endswith(diff))
        self.assertEqual(req.response("accept", None), {"decision": "accept"})
        item["changes"][0]["diff"] = "字" * 100000
        s.apply({"method": "item/started", "params": {"turnId": "turn", "item": item}})
        self.assertEqual(req.public()["contextIssue"], "oversize")
        with self.assertRaises(Conflict):
            req.response("accept", None)


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.socket = Path(self.tmp.name) / "server.sock"
        self.requests = []
        self.reply = None
        self.ws = None
        self.account_notice = False
        self.server = await unix_serve(self.handle, path=str(self.socket))
        self.m = SessionManager(self.socket, frozenset({T}))
        self.task = asyncio.create_task(self.m.run())

    async def asyncTearDown(self):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        self.server.close()
        await self.server.wait_closed()
        self.tmp.cleanup()

    async def until(self, predicate):
        async with asyncio.timeout(5):
            while not predicate():
                await asyncio.sleep(0.01)

    async def transmit(self, msg):
        await self.ws.send(json.dumps(msg))

    async def handle(self, ws):
        self.ws = ws
        async for raw in ws:
            msg = json.loads(raw)
            method, params = msg.get("method"), msg.get("params", {})
            if method is None and "result" in msg:
                self.reply = msg
                await self.transmit(
                    {"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": msg["id"]}}
                )
                continue
            if "id" not in msg:
                continue
            self.requests.append((method, params))
            result = {}
            if method == "thread/loaded/list":
                if not self.account_notice:
                    self.account_notice = True
                    await self.transmit({"method": "account/updated", "params": {}})
                result = {"data": [T, OTHER]}
            elif method == "thread/list":
                result = {"data": [metadata(i) for i in params.get("includedThreadIds", [])]}
            elif method == "thread/read":
                result = {"thread": metadata(params["threadId"])}
            elif method == "thread/resume":
                result = {"thread": metadata(), "initialTurnsPage": {"data": []}}
                await self.transmit(
                    {
                        "id": 7,
                        "method": APPROVAL,
                        "params": {
                            "threadId": T,
                            "availableDecisions": ["accept", "decline"],
                            "command": "example",
                            "cwd": "/workspace/test",
                        },
                    }
                )
            elif method == "turn/start":
                result = {"turn": {"id": "turn1", "status": "inProgress", "items": []}}
            await self.transmit({"id": msg["id"], "result": result})

    async def test_discovery_attachment_replay_answer_message(self):
        await self.until(lambda: T in self.m.states and self.m.states[T].attached)
        self.assertEqual(list(self.m.states), [T])
        s = self.m.states[T]
        self.assertEqual(len(s.pending), 1)
        key = next(iter(s.pending))
        await self.m.answer(T, key, "decline", None)
        await self.until(lambda: not s.pending)
        self.assertEqual(self.reply, {"id": 7, "result": {"decision": "decline"}})
        with self.assertRaises(Conflict):
            await self.m.answer(T, key, "accept", None)
        await self.m.send_message(T, "Test", None)
        self.assertIn("turn1", s.turns)
        self.assertTrue(all(p.get("threadId") != OTHER for _, p in self.requests))
        resume = next(p for method, p in self.requests if method == "thread/resume")
        self.assertEqual(set(resume), {"threadId", "excludeTurns", "initialTurnsPage"})


class ScanTests(unittest.IsolatedAsyncioTestCase):
    async def test_recover_approval_exact_scope_and_recheck_before_send(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"))
        s = m.states[T] = ThreadState(T, metadata(), attached=True)
        m.connected = True
        m.rpc = AsyncMock()
        req = s.pending["fixture"] = Pending(
            "fixture",
            9,
            APPROVAL,
            {"threadId": T, "turnId": "turn", "itemId": "item", "command": "printf fixture"},
        )
        item = {"id": "item", "type": "commandExecution", "command": "printf fixture", "cwd": "/fixture"}
        m.rpc.call.return_value = {"data": [{"turnId": "other", "item": item}]}
        await m.recover_approval_contexts(s)
        self.assertNotIn("accept", req.public()["options"])
        self.assertEqual(m.rpc.call.await_count, 1)
        await m.recover_approval_contexts(s)
        self.assertEqual(m.rpc.call.await_count, 1)  # bounded cooldown
        req.context_retry_at = 0
        m.rpc.call.return_value = {"data": [{"turnId": "turn", "item": item}]}
        await m.recover_approval_contexts(s)
        m.rpc.call.assert_awaited_with(
            "thread/items/read", {"threadId": T, "turnId": "turn", "itemIds": ["item"]}, timeout=2
        )
        self.assertEqual(req.public()["cwd"], "/fixture")

        async def respond(request_id, payload, *, before_send):
            before_send()
            self.assertEqual((request_id, payload), (9, {"decision": "accept"}))

        m.rpc.respond.side_effect = respond
        await m.answer(T, req.key, "accept", None)
        self.assertTrue(req.submitted)

    async def test_pending_resolved_during_context_read(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"))
        s = m.states[T] = ThreadState(T, metadata(), attached=True)
        m.connected = True
        m.rpc = AsyncMock()
        req = s.pending["fixture"] = Pending(
            "fixture",
            9,
            "item/fileChange/requestApproval",
            {"threadId": T, "turnId": "turn", "itemId": "file"},
        )

        async def read(*args, **kwargs):
            s.pending.clear()
            return {
                "data": [
                    {
                        "turnId": "turn",
                        "item": {
                            "id": "file",
                            "type": "fileChange",
                            "changes": [{"path": "fixture", "diff": "+fixture", "kind": {"type": "add"}}],
                        },
                    }
                ]
            }

        m.rpc.call.side_effect = read
        await m.recover_approval_contexts(s)
        self.assertIsNone(req.item_context)
        self.assertEqual(s.public_pending(), [])
        m.rpc.respond.assert_not_called()

    async def test_terminal_resolution_while_waiting_for_response_send_lock(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"))
        s = m.states[T] = ThreadState(T, metadata(), attached=True)
        s.pending["fixture"] = Pending(
            "fixture",
            42,
            APPROVAL,
            {
                "threadId": T,
                "command": "printf fixture",
                "cwd": "/fixture",
                "availableDecisions": ["accept", "decline"],
            },
        )
        m.connected = True
        m.rpc = AsyncMock()
        entered = asyncio.Event()
        release = asyncio.Event()
        sent = []

        async def respond(req, payload, *, before_send):
            entered.set()
            await release.wait()
            before_send()
            sent.append((req, payload))

        m.rpc.respond.side_effect = respond
        task = asyncio.create_task(m.answer(T, "fixture", "decline", None, "operation"))
        await asyncio.wait_for(entered.wait(), 1)
        m.event({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}}, 1)
        release.set()
        with self.assertRaises(Conflict):
            await task
        self.assertEqual(sent, [])

    async def test_attach_successful_resume_of_unmaterialized_blank_history(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"))
        state = m.states[T] = ThreadState(T, metadata())
        m.rpc = AsyncMock()
        m.rpc.request.side_effect = [
            ({"thread": metadata()}, 1),
            RpcError(-32600, "RPC error", reason="history_not_materialized"),
        ]
        await m.attach(state)
        self.assertTrue(state.attached)
        self.assertEqual(state.turns, {})
        self.assertEqual(state.attach_note, "")

    async def test_attach_reads_latest_user_item_time_for_historical_steer(self):
        from unittest.mock import AsyncMock

        manager = SessionManager(Path("/unused"))
        state = manager.states[T] = ThreadState(T, metadata())
        manager.rpc = AsyncMock()
        item = {"id": "steer", "type": "userMessage", "content": [{"type": "text", "text": "Follow up"}]}
        manager.rpc.request.return_value = (
            {
                "thread": metadata(),
                "initialTurnsPage": {"data": [{"id": "turn", "startedAt": 10, "items": [item]}]},
            },
            1,
        )
        manager.rpc.call.return_value = {
            "data": [{"turnId": "turn", "item": dict(item), "startedAtMs": 20000}]
        }
        await manager.attach(state)
        self.assertEqual(state.summary()["lastInputAt"], 20)
        manager.rpc.call.assert_awaited_once_with(
            "thread/items/read", {"threadId": T, "turnId": "turn", "itemIds": ["steer"]}
        )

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
        messages = await m.transcript(T, None, 2, "messages")
        self.assertEqual([i["id"] for t in messages["turns"] for i in t["items"]], ["user", "reply"])
        self.assertTrue(messages["turns"][0]["hasActivity"])
        self.assertNotIn("fixture output", json.dumps(messages))
        self.assertNotIn("fixture diff", json.dumps(messages))
        self.assertTrue(all("turnId" not in c.args[1] for c in m.rpc.call.call_args_list))
        older = await m.transcript(T, messages["nextCursor"], 2, "messages")
        self.assertEqual(older["turns"][0]["items"][0]["id"], "older")
        activity = await m.turn_activity(T, "turn", None, 2)
        self.assertEqual([i["id"] for i in activity["items"]], ["command", "diff"])
        self.assertEqual(activity["items"][0]["output"], "fixture output")
        self.assertEqual(m.rpc.call.call_args_list[-1].args[1]["turnId"], "turn")
        with self.assertRaises(KeyError):
            await m.turn_activity(OTHER, "turn", None, 2)

    async def test_transcript_preserves_per_item_times_when_live_cache_lacks_them(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        s = ThreadState(T, metadata())
        m.states[T] = s
        s.put_item("fixture-turn", {"id": "reply", "type": "agentMessage", "text": "Live fixture"})
        m.connected = True
        m.rpc = AsyncMock()
        m.rpc.call.return_value = {"data": list(reversed(chat_entries())), "nextCursor": None}
        data = await m.transcript(T, None, 30, "messages")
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
        running = (await m.transcript(T, None, view="messages"))["turns"][0]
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
            done = (await m.transcript(T, None, view="messages"))["turns"][0]
            self.assertEqual(done["status"], "completed")
            self.assertEqual(done["completedAt"], 1330)
            self.assertEqual(done["durationMs"], 330250)
        self.assertTrue(all(call.args[0] == "thread/items/list" for call in m.rpc.call.call_args_list))
        self.assertIsNone(m.completed_duration({"status": "completed", "completedAt": 1330}))
        self.assertIsNone(
            m.completed_duration({"status": "interrupted", "completedAt": 1330, "durationMs": 1000})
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
        self.assertEqual(await m.transcript(T, None, 30, "messages"), {"turns": [], "nextCursor": None})
        self.assertEqual(await m.history(T, None), {"turns": [], "nextCursor": None})
        self.assertEqual(await m.last_message_time(T), {"lastMessageAt": None})
        from codex_rc.history_search import HistorySearch

        search = await HistorySearch(m).page(T, "fixture", None)
        self.assertEqual(search["matches"], [])
        self.assertEqual(search["scanned"], 0)
        self.assertIsNone(search["nextCursor"])
        self.assertTrue(state.attached)
        materialized = True
        self.assertTrue((await m.transcript(T, None, 30, "messages"))["turns"])
        await m.transcript(T, None, 30, "messages", "fixture-turn")

    async def test_blank_history_fallback_does_not_hide_other_errors_or_nonempty_history(self):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), frozenset({T}))
        state = m.states[T] = ThreadState(T, metadata(), attached=True)
        m.connected = True
        m.rpc = AsyncMock()
        unavailable = RpcError(-32601, "RPC error", reason="items_list_unavailable")
        m.rpc.call.side_effect = [RpcError(-32600, "RPC error")]
        with self.assertRaises(RpcError):
            await m.transcript(T, None, 30, "messages")
        m.rpc.call.side_effect = [unavailable, {"data": [{"id": "previous"}], "nextCursor": None}]
        with self.assertRaises(RpcError):
            await m.transcript(T, None, 30, "messages")
        m.rpc.call.side_effect = unavailable
        with self.assertRaises(RpcError):
            await m.transcript(T, "older", 30, "messages")
        state.put_item("turn", {"id": "item", "type": "agentMessage", "text": "Existing fixture"})
        with self.assertRaises(RpcError):
            await m.transcript(T, None, 30, "messages")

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
        recent = await m.transcript(T, None)
        self.assertIsNotNone(recent["nextCursor"])
        earlier = await m.transcript(T, recent["nextCursor"])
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
            tail = await m.transcript(T, earlier["nextCursor"])
            self.assertEqual(tail, {"turns": [], "nextCursor": None})
        with self.assertRaises(KeyError):
            await m.transcript(OTHER, None)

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
        recent = await m.transcript(T, None, 30, "messages")
        older = await m.transcript(T, recent["nextCursor"], 30, "messages")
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
            await m.transcript(T, "same")

    async def test_all_pages_active_roots_only_and_no_turn_operations(self):
        class DiscoveryRpc:
            def __init__(self):
                self.pages = [[T, "child"], [OTHER, "closed", "custom"]]
                self.calls = []

            async def call(self, method, params):
                self.calls.append((method, params))
                if method == "thread/list":
                    return {"data": [metadata(i) for i in params.get("includedThreadIds", [])]}
                self.assert_method(method, "thread/loaded/list")
                n = int(params.get("cursor") or 0)
                return {"data": self.pages[n], "nextCursor": str(n + 1) if n + 1 < len(self.pages) else None}

            @staticmethod
            def assert_method(actual, expected):
                if actual != expected:
                    raise AssertionError(actual)

            async def request(self, method, params):
                self.calls.append((method, params))
                ident = params["threadId"]
                meta = metadata(ident)
                if ident == "child":
                    meta["source"] = {"subAgent": "other"}
                if ident == "closed":
                    meta["status"] = {"type": "notLoaded"}
                if ident == "custom":
                    meta["source"] = {"custom": "fixture"}
                if method == "thread/read":
                    return {"thread": meta}, 1
                self.assert_method(method, "thread/resume")
                return {"thread": meta, "initialTurnsPage": {"data": []}}, 2

        m = SessionManager(Path("/unused"))
        rpc = DiscoveryRpc()
        m.rpc = rpc
        m.connected = True
        first = await m.scan()
        self.assertEqual(first, {"total": 3, "added": 3, "removed": 0, "unreadable": 0})
        self.assertEqual(set(m.states), {T, OTHER, "custom"})
        rpc.pages = [[T, "new"]]
        second = await m.scan()
        self.assertEqual(second, {"total": 2, "added": 1, "removed": 2, "unreadable": 0})
        self.assertTrue(
            all(
                method in {"thread/loaded/list", "thread/list", "thread/read", "thread/resume"}
                for method, _ in rpc.calls
            )
        )

    async def test_manual_scan_rejects_disconnected_server(self):
        m = SessionManager(Path("/unused"), frozenset({T}))
        with self.assertRaises(Conflict):
            await m.scan()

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
        result = await m.history(T, None)
        self.assertEqual([t["id"] for t in result["turns"]], ["a", "b", "c"])
        self.assertEqual(result["nextCursor"], "next")
        result = await m.history(T, "next")
        self.assertEqual([t["id"] for t in result["turns"]], ["z"])
        with self.assertRaises(KeyError):
            await m.history(OTHER, None)
        self.assertEqual(len(m.states[T].turns), 0)
        self.assertTrue(
            all(
                call.args[0] == "thread/turns/list" and call.args[1]["threadId"] == T
                for call in m.rpc.call.call_args_list
            )
        )


class SavedThreadTests(unittest.IsolatedAsyncioTestCase):
    def manager(self, allowlist=frozenset()):
        from unittest.mock import AsyncMock

        m = SessionManager(Path("/unused"), allowlist)
        m.rpc = AsyncMock()
        m.connected = True
        return m

    async def test_latest_message_time_cold_read_is_bounded_and_scoped(self):
        m = self.manager(frozenset({T}))
        calls = []

        async def rpc(method, params):
            calls.append((method, params))
            if method == "thread/list":
                self.assertTrue(params["currentAccountOnly"])
                self.assertEqual(params["includedThreadIds"], [T])
                return {"data": [metadata(T, {"type": "notLoaded"})]}
            self.assertEqual(method, "thread/items/list")
            self.assertNotIn("deferOutput", params)
            if not params.get("cursor"):
                return {
                    "data": [
                        {
                            "item": {"id": "tool", "type": "commandExecution", "command": "fixture"},
                            "completedAtMs": 99000,
                        }
                    ],
                    "nextCursor": "older",
                }
            return {
                "data": [
                    {
                        "item": {"id": "msg", "type": "agentMessage", "text": "Fixture"},
                        "startedAtMs": 2000,
                        "completedAtMs": 3001,
                    }
                ]
            }

        m.rpc.call.side_effect = rpc
        self.assertEqual(await m.last_message_time(T), {"lastMessageAt": 3.001})
        self.assertEqual(
            [method for method, _ in calls], ["thread/list", "thread/items/list", "thread/items/list"]
        )
        self.assertNotIn(T, m.states)
        with self.assertRaises(KeyError):
            await m.last_message_time(OTHER)
        self.assertEqual(len(calls), 3)
        calls.clear()
        self.assertEqual(await m.last_message_time(T, archived=True), {"lastMessageAt": 3.001})
        self.assertTrue(calls[0][1]["archived"])

    async def test_saved_list_only_current_account_inactive_roots_and_search(self):
        m = self.manager()
        saved = metadata("saved", {"type": "notLoaded"})
        child = metadata("child", {"type": "notLoaded"}) | {"parentThreadId": "saved"}
        ephemeral = metadata("ephemeral", {"type": "notLoaded"}) | {"ephemeral": True}
        m.rpc.call.return_value = {
            "data": [saved, child, ephemeral, metadata("active")],
            "nextCursor": "next",
        }
        result = await m.saved_threads("page1", "example")
        self.assertEqual([t["id"] for t in result["threads"]], ["saved"])
        self.assertEqual(result["nextCursor"], "next")
        method, params = m.rpc.call.call_args.args
        self.assertEqual(method, "thread/list")
        self.assertTrue(params["currentAccountOnly"])
        self.assertFalse(params["archived"])
        self.assertEqual(params["searchTerm"], "example")
        self.assertEqual(params["cursor"], "page1")
        m.rpc.request.assert_not_called()
        ident = "00000000-0000-7000-8000-000000000001"
        await m.saved_threads(None, ident)
        self.assertEqual(m.rpc.call.call_args.args[1]["includedThreadIds"], [ident])
        self.assertNotIn("searchTerm", m.rpc.call.call_args.args[1])

    async def test_catalog_is_passive_and_cold_reads_are_scoped(self):
        m = self.manager(frozenset({T, OTHER}))
        m.states[T] = ThreadState(T, metadata(T))
        saved = metadata(OTHER, {"type": "notLoaded"}) | {"recencyAt": 123}
        calls = []

        async def rpc(method, params, **kwargs):
            calls.append((method, params))
            if method == "thread/list":
                return {
                    "data": [
                        metadata(T),
                        saved,
                        metadata("outside"),
                        metadata("child") | {"parentThreadId": T},
                    ]
                }
            if method == "thread/items/list":
                return {
                    "data": [
                        {
                            "turnId": "cold-turn",
                            "item": {"id": "msg", "type": "agentMessage", "text": "Fixture"},
                        }
                    ]
                }
            if method == "thread/turns/list":
                self.assertEqual(params["itemsView"], "notLoaded")
                return {
                    "data": [
                        {
                            "id": "cold-turn",
                            "status": "completed",
                            "startedAt": 1000,
                            "completedAt": 1330,
                            "items": [],
                        }
                    ]
                }
            if method == "thread/items/read":
                return {
                    "data": [
                        {
                            "turnId": "cold-turn",
                            "item": {"id": "msg", "type": "agentMessage", "text": "Fixture"},
                        }
                    ]
                }
            raise AssertionError(method)

        m.rpc.call.side_effect = rpc
        directory = await m.saved_threads(None, "", catalog=True)
        self.assertEqual({row["id"] for row in directory["threads"]}, {T, OTHER})
        cold = next(row for row in directory["threads"] if row["id"] == OTHER)
        self.assertEqual(cold["recencyAt"], 123)
        self.assertEqual(cold["status"], "notLoaded")
        self.assertFalse(cold["canSend"])
        self.assertTrue(calls[0][1]["useStateDbOnly"])
        self.assertTrue(calls[0][1]["currentAccountOnly"])
        self.assertEqual(calls[0][1]["sortKey"], "recency_at")
        self.assertEqual(set(m.states), {T})
        scope = await m.read_scope(OTHER)
        self.assertFalse(scope.live)
        self.assertFalse(scope.state.summary()["canSend"])
        page = await m.transcript(OTHER, None, view="messages")
        self.assertEqual(page["turns"][0]["items"][0]["text"], "Fixture")
        self.assertEqual(page["turns"][0]["durationMs"], 330000)
        self.assertEqual(page["turns"][0]["completedAt"], 1330)
        item = await m.item_content(OTHER, "cold-turn", "msg", "text", 0)
        self.assertEqual(item["text"], "Fixture")
        from codex_rc.history_search import HistorySearch

        matches = await HistorySearch(m).page(OTHER, "fixture", None)
        self.assertEqual(matches["matches"][0]["itemId"], "msg")
        self.assertEqual(set(m.states), {T})
        with self.assertRaises(KeyError):
            await m.send_message(OTHER, "Must not send", None)
        before = len(calls)
        with self.assertRaises(KeyError):
            await m.transcript("outside", None)
        self.assertEqual(len(calls), before)
        m.event({"method": "thread/archived", "params": {"threadId": OTHER}}, 5)
        with self.assertRaises(Conflict):
            m.validate_read(scope)
        m.rpc.request.assert_not_awaited()
        self.assertTrue(
            all(
                method in {"thread/list", "thread/items/list", "thread/items/read", "thread/turns/list"}
                for method, _ in calls
            )
        )

    async def test_resume_cold_thread_reuses_id_and_never_starts_a_turn(self):
        m = self.manager(frozenset({T}))
        m.rpc.call.return_value = {"data": [metadata(T, {"type": "notLoaded"})]}
        m.rpc.request.return_value = (
            {
                "thread": metadata(T),
                "initialTurnsPage": {
                    "data": [
                        {
                            "id": "old-turn",
                            "status": "completed",
                            "items": [{"id": "old-item", "type": "agentMessage", "text": "existing history"}],
                        }
                    ]
                },
            },
            7,
        )
        result = await m.resume_saved(T)
        self.assertEqual(result["thread"]["id"], T)
        self.assertTrue(result["thread"]["attached"])
        self.assertEqual(result["thread"]["status"], "idle")
        self.assertEqual(list(m.states[T].turns), ["old-turn"])
        self.assertEqual(m.rpc.call.call_args_list[0].args[0], "thread/list")
        self.assertEqual(m.rpc.call.call_args_list[0].args[1]["includedThreadIds"], [T])
        self.assertEqual(
            m.rpc.call.call_args_list[1].args,
            ("thread/items/read", {"threadId": T, "turnId": "old-turn", "itemIds": ["old-item"]}),
        )
        method, params = m.rpc.request.call_args.args
        self.assertEqual(method, "thread/resume")
        self.assertEqual(set(params), {"threadId", "excludeTurns", "initialTurnsPage"})
        self.assertEqual(len(m.state()["threads"]), 1)
        await m.resume_saved(T)
        m.rpc.request.assert_awaited_once()
        with self.assertRaises(KeyError):
            await m.resume_saved(OTHER)
        self.assertEqual(m.rpc.call.await_count, 3)

    async def test_unauthorized_or_failed_resume_does_not_leave_phantom_thread(self):
        m = self.manager()
        m.rpc.call.return_value = {"data": []}
        with self.assertRaises(KeyError):
            await m.resume_saved(T)
        m.rpc.request.assert_not_called()
        m.rpc.call.return_value = {"data": [metadata(T, {"type": "notLoaded"})]}
        m.rpc.request.side_effect = RpcError(-32600, "unavailable")
        with self.assertRaises(RpcError):
            await m.resume_saved(T)
        self.assertNotIn(T, m.states)
