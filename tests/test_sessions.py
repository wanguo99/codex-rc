from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from websockets.asyncio.server import unix_serve

from unix_transport_fixture import LocalUnixTransport
from codex_rc.async_questions import AsyncQuestion
from codex_rc.server.runtime import TargetConnections
from codex_rc.lifecycle import is_busy
from codex_rc.sessions import QUESTION, PERMISSION, Conflict, Pending, SessionManager, ThreadState
from codex_rc.rpc import RpcError
from extension_fixtures import FIXTURE_TIME, chat_entries

T = "test-thread"
OTHER = "other-thread"
APPROVAL = "item/commandExecution/requestApproval"
ROUTING_READY = {
    "method": "account/updated",
    "params": {"authMode": "chatgpt", "planType": "plus", "reason": "workspaceRoutingReady"},
}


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


def history_pages(case, entries, *, timing=None):
    """Synthetic newest-first history with distinct turn and per-turn item cursors."""
    by_turn = {}
    for entry in entries:
        by_turn.setdefault(entry["turnId"], []).append(entry)
    turns = list(by_turn)
    positions = [None, *("before:" + key for key in turns[:-1])]

    async def read(method, params, **kwargs):
        case.assertEqual(params["threadId"], T)
        case.assertEqual(params["sortDirection"], "desc")
        cursor = params.get("cursor")
        if method == "thread/turns/list":
            case.assertEqual(params["itemsView"], "notLoaded")
            case.assertEqual(params["limit"], 1)
            index = positions.index(cursor)
            key = turns[index]
            turn = {"id": key, "status": "completed", "items": [], "itemsView": "notLoaded"}
            return {
                "data": [turn | (timing or {})],
                "nextCursor": positions[index + 1] if index + 1 < len(turns) else None,
            }
        case.assertEqual(method, "thread/items/list")
        case.assertTrue(params["deferImages"])
        case.assertIn(params["limit"], range(1, 17))
        key = params["turnId"]
        rows = by_turn[key]
        offset = 0
        if cursor is not None:
            prefix, value = cursor.rsplit(":", 1)
            case.assertEqual(prefix, "items:" + key)
            offset = int(value)
        end = offset + params["limit"]
        return {"data": rows[offset:end], "nextCursor": f"items:{key}:{end}" if end < len(rows) else None}

    return read


class StateTests(unittest.TestCase):
    def test_routing_ready_preserves_connection_during_and_after_initialization(self):
        manager = SessionManager()
        manager.connected = True
        epoch = manager.epoch
        control = manager.last_control_seq
        manager.event(ROUTING_READY, 1)
        self.assertEqual(manager.last_seq, 1)
        self.assertEqual(manager.last_control_seq, control)
        self.assertTrue(manager.connected)
        self.assertFalse(manager.synchronized)
        self.assertEqual(manager.epoch, epoch)
        manager.synchronized = True
        state = manager.states[T] = ThreadState(T, metadata(), attached=True)
        manager.verified.add(T)
        manager.event(ROUTING_READY, 2)
        manager.event(
            ROUTING_READY | {"params": ROUTING_READY["params"] | {"authMode": "chatgptAuthTokens"}}, 3
        )
        self.assertEqual(manager.last_seq, 3)
        self.assertEqual(manager.last_control_seq, control)
        self.assertTrue(manager.connected)
        self.assertTrue(manager.synchronized)
        self.assertEqual(manager.epoch, epoch)
        self.assertIs(manager.states[T], state)
        self.assertIn(T, manager.verified)

    def test_account_update_retires_connection_even_when_followed_by_routing_ready(self):
        for update in (
            {"params": {"authMode": "apikey", "planType": None, "reason": None}},
            {"params": {"authMode": "chatgpt", "planType": "plus", "reason": "unknown"}},
            {"params": {"authMode": "chatgpt", "planType": "plus", "reason": "futureReason"}},
            {"params": {"authMode": "chatgpt", "planType": "plus"}},
            {"params": {"authMode": None, "planType": None, "reason": "workspaceRoutingReady"}},
            {"params": {"authMode": "apikey", "planType": None, "reason": "workspaceRoutingReady"}},
            ROUTING_READY | {"id": 77},
            {},
        ):
            with self.subTest(update=update):
                manager = SessionManager()
                manager.connected = manager.synchronized = True
                epoch = manager.epoch
                manager.event({"method": "account/updated"} | update, 1)
                self.assertFalse(manager.connected)
                self.assertFalse(manager.synchronized)
                self.assertNotEqual(manager.epoch, epoch)
                retired = manager.epoch
                manager.event(ROUTING_READY, 2)
                self.assertFalse(manager.connected)
                self.assertFalse(manager.synchronized)
                self.assertEqual(manager.epoch, retired)

    def test_only_current_socket_events_can_retire_a_session(self):
        # The runtime creates an independent native session per transport.
        runtime = TargetConnections(None, lambda *args, **kwargs: object())
        old_manager, previous = runtime._new_session(None, None)
        manager, current = runtime._new_session(None, None)
        self.assertIsNot(old_manager, manager)
        state = manager.states[T] = ThreadState(T, metadata(), attached=True)
        manager.verified.add(T)
        archive = {"method": "thread/archived", "params": {"threadId": T}}
        previous.event(archive, 20)
        self.assertIs(manager.states[T], state)
        self.assertEqual(manager.last_seq, 0)
        current.event(archive, 1)
        self.assertNotIn(T, manager.states)
        self.assertEqual(manager.removed_at[T], 1)
        previous.event({"method": "thread/started", "params": {"thread": metadata()}}, 21)
        self.assertNotIn(T, manager.states)
        self.assertEqual(manager.last_seq, 1)
        current.event({"method": "thread/started", "params": {"thread": metadata()}}, 2)
        self.assertNotIn(T, manager.states)
        self.assertEqual(manager.removed_at[T], 1)

    def test_thread_facts_preserve_projection_and_distinguish_local_and_native_activity(self):
        state = ThreadState(T, metadata(), attached=True)
        state.async_pending["question"] = AsyncQuestion("question", "fixture-item", {"id": "q"})
        facts = state.facts()
        view = state.summary()
        self.assertTrue(view["needsAttention"])
        self.assertFalse(view["blockingAttention"])
        self.assertTrue(facts.direct_input_ready)
        self.assertTrue(is_busy(state, {"type": "idle"}))

        state.async_pending.clear()
        state.pending_uncertain = True
        view = state.summary()
        self.assertTrue(view["pendingUncertain"])
        self.assertTrue(view["blockingAttention"])
        self.assertEqual(view["pendingCount"], 0)
        self.assertFalse(state.facts().direct_input_ready)
        self.assertTrue(facts.direct_input_ready)

        state.pending_uncertain = False
        state.metadata["status"] = {"type": "active", "activeFlags": ["waitingOnApproval"]}
        self.assertTrue(state.summary()["blockingAttention"])
        self.assertFalse(is_busy(state, {"type": "idle"}))
        state.metadata["status"] = {"type": "active"}
        self.assertFalse(state.facts().direct_input_ready)
        state.active_turn = "fixture-turn"
        self.assertTrue(state.facts().direct_input_ready)

        for status in ({"type": "notLoaded"}, None):
            with self.subTest(status=status):
                saved = ThreadState(T, {**metadata(), "status": status, "canAcceptDirectInput": False})
                self.assertEqual(saved.summary()["status"], "notLoaded")
                self.assertFalse(saved.summary()["attached"])
                self.assertFalse(saved.summary()["canSend"])
                self.assertFalse(saved.facts().direct_input_ready)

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

    def test_pending_kept_until_resolved_and_scoped(self):
        m = SessionManager(frozenset({T}))
        m.states[T] = ThreadState(T, metadata())
        request = {
            "id": 42,
            "method": APPROVAL,
            "params": {
                "threadId": T,
                "availableDecisions": ["accept", "decline"],
                "command": "example",
                "cwd": "/workspace/test",
            },
        }
        m.event(request, 1)
        m.event(request, 2)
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
        m = SessionManager()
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
        runtime = TargetConnections(None, lambda *args, **kwargs: LocalUnixTransport(self.socket))
        self.m, self.rpc = runtime._new_session(None, None)
        self.m.allowlist = frozenset({T})
        initial_epoch = self.m.epoch
        await runtime.verify_catalog(self.rpc, self.m, lambda: None)
        self.assertNotEqual(initial_epoch, self.m.epoch)
        self.m.connected = self.m.synchronized = True
        await self.m.scan()

    async def asyncTearDown(self):
        self.m.reset_scan()
        await self.rpc.close()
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
                result = {"data": [T, OTHER]}
            elif method == "thread/list":
                if not self.account_notice:
                    self.account_notice = True
                    await self.transmit({"method": "account/updated", "params": {}})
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
        self.assertTrue(resume["excludeTurns"])
        self.assertEqual(
            resume["initialTurnsPage"], {"limit": 1, "itemsView": "notLoaded", "sortDirection": "desc"}
        )


class ScanTests(unittest.IsolatedAsyncioTestCase):
    async def test_recover_approval_exact_scope_and_recheck_before_send(self):
        from unittest.mock import AsyncMock

        m = SessionManager()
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

        m = SessionManager()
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

        m = SessionManager()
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

        m = SessionManager()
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

    async def test_attach_replays_status_and_name_after_resume_with_later_history_snapshot(self):
        from unittest.mock import AsyncMock

        manager = SessionManager()
        state = manager.states[T] = ThreadState(T, metadata())
        manager.rpc = AsyncMock()

        async def request(method, params):
            self.assertEqual(params["threadId"], T)
            if method == "thread/resume":
                return {"thread": metadata()}, 1
            self.assertEqual(method, "thread/turns/list")
            self.assertEqual(
                params, {"threadId": T, "limit": 1, "itemsView": "notLoaded", "sortDirection": "desc"}
            )
            manager.event(
                {"method": "thread/name/updated", "params": {"threadId": T, "name": "Fixture name"}}, 2
            )
            manager.event(
                {
                    "method": "thread/status/changed",
                    "params": {
                        "threadId": T,
                        "status": {"type": "active", "activeFlags": ["waitingOnApproval"]},
                    },
                },
                3,
            )
            delta = {"threadId": T, "turnId": "turn", "itemId": "answer", "delta": "first"}
            manager.event({"method": "item/agentMessage/delta", "params": delta}, 4)
            manager.event({"id": 42, "method": APPROVAL, "params": {"threadId": T}}, 5)
            manager.event({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}}, 6)
            turn = {
                "id": "turn",
                "status": "inProgress",
                "items": [{"id": "answer", "type": "agentMessage", "text": "first"}],
            }
            return {"data": [turn]}, 7

        async def read_timing(method, params):
            self.assertEqual(method, "thread/items/read")
            delta = {"threadId": T, "turnId": "turn", "itemId": "answer", "delta": " second"}
            manager.event({"method": "item/agentMessage/delta", "params": delta}, 8)
            return {"data": []}

        manager.rpc.request.side_effect = request
        manager.rpc.call.side_effect = read_timing
        await manager.attach(state)
        self.assertTrue(state.attached)
        self.assertEqual(state.summary()["title"], "Fixture name")
        self.assertEqual(state.summary()["flags"], ["waitingOnApproval"])
        self.assertEqual(state.turns["turn"]["items"][0]["text"], "first second")
        self.assertEqual(state.public_pending(), [])

    async def test_abandoned_attach_preserves_replacement_buffer(self):
        from unittest.mock import AsyncMock

        manager = SessionManager()
        state = manager.states[T] = ThreadState(T, metadata())
        previous = manager.rpc = AsyncMock()
        newer_buffer = []

        async def request(method, params):
            manager.epoch = "replacement"
            manager.rpc = AsyncMock()
            state.buffer = newer_buffer
            return {"thread": {**metadata(), "name": "Stale"}}, 1

        previous.request.side_effect = request
        await manager.attach(state)
        self.assertIs(state.buffer, newer_buffer)
        self.assertEqual(state.summary()["title"], "Test")
        self.assertFalse(state.attached)

    async def test_attach_reads_latest_user_item_time_for_historical_steer(self):
        from unittest.mock import AsyncMock

        manager = SessionManager()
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

        m = SessionManager()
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
        m = SessionManager(frozenset({T}))
        with self.assertRaises(Conflict):
            await m.scan()


class SavedThreadTests(unittest.IsolatedAsyncioTestCase):
    def manager(self, allowlist=frozenset()):
        from unittest.mock import AsyncMock

        m = SessionManager(allowlist)
        m.rpc = AsyncMock()
        m.connected = True
        return m

    async def test_message_view_omits_activity_payload_without_losing_interactions(self):
        m = self.manager()
        s = m.states[T] = ThreadState(T, metadata())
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
        m.rpc.call.side_effect = history_pages(
            self, [{"turnId": "turn", "item": item} for item in reversed(s.turns["turn"]["items"])]
        )
        data = await m.history.transcript(T, None)
        self.assertEqual([i["id"] for i in data["turns"][0]["items"]], ["message"])
        self.assertTrue(data["turns"][0]["hasActivity"])
        self.assertEqual(len(s.public_pending()), 1)
        self.assertNotIn("fixture output", json.dumps(data))
        self.assertNotIn("fixture diff", json.dumps(data))
        self.assertEqual(len(s.turns["turn"]["items"]), 3)

    async def test_transcript_counts_items_across_turns_without_mutating_cache(self):
        m = self.manager()
        s = m.states[T] = ThreadState(T, metadata())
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
        entries = [
            {"turnId": turn["id"], "item": item}
            for turn in reversed(s.turns.values())
            for item in reversed(turn["items"])
        ]
        m.rpc.call.side_effect = history_pages(self, entries)
        d = await m.history.transcript(T, None)
        self.assertTrue(d["nextCursor"])
        self.assertTrue(d["prefetchOlder"])
        self.assertEqual([t["id"] for t in d["turns"]], ["2"])
        self.assertEqual([len(t["items"]) for t in d["turns"]], [20])
        self.assertEqual(
            [(c.args[0], c.args[1]["limit"]) for c in m.rpc.call.call_args_list],
            [("thread/turns/list", 1), ("thread/items/list", 4), ("thread/items/list", 16)],
        )
        older = await m.history.transcript(T, d["nextCursor"])
        self.assertTrue(older["nextCursor"])
        self.assertEqual([t["id"] for t in older["turns"]], ["0", "1"])
        self.assertEqual([len(t["items"]) for t in older["turns"]], [10, 20])
        self.assertEqual(older["turns"][0]["items"][0]["id"], "0-10")
        tail = await m.history.transcript(T, older["nextCursor"])
        self.assertIsNone(tail["nextCursor"])
        self.assertEqual([t["id"] for t in tail["turns"]], ["0"])
        self.assertEqual(
            [i["id"] for page in (tail, older, d) for turn in page["turns"] for i in turn["items"]],
            [f"{n}-{i}" for n in range(3) for i in range(20)],
        )
        self.assertEqual(len(s.public_pending()), 1)
        self.assertEqual(sum(len(t["items"]) for t in s.turns.values()), 60)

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
            self.assertTrue(params["deferImages"])
            self.assertEqual(params["limit"], 16 if params.get("cursor") else 4)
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
        expected = {"lastMessageAt": 3.001, "lastInputAt": None}
        self.assertEqual(await m.history.last_message_time(T), expected)
        self.assertEqual(
            [method for method, _ in calls], ["thread/list", "thread/items/list", "thread/items/list"]
        )
        self.assertNotIn(T, m.states)
        with self.assertRaises(KeyError):
            await m.history.last_message_time(OTHER)
        self.assertEqual(len(calls), 3)
        calls.clear()
        self.assertEqual(await m.history.last_message_time(T, archived=True), expected)
        self.assertTrue(calls[0][1]["archived"])

    async def test_cold_input_and_reply_times_share_a_bounded_read(self):
        m = self.manager()
        user = {"type": "userMessage", "content": [{"type": "text", "text": "Fixture"}]}
        reply = {"type": "agentMessage", "text": "Fixture response"}
        meta = metadata(T, {"type": "notLoaded"})
        pages = [
            [{"item": reply, "completedAtMs": 9001}],
            [{"item": {"type": "fileChange"}, "completedAtMs": 8000}],
            [{"item": user, "startedAtMs": 2002, "completedAtMs": 3000}],
        ]
        cursors = []

        async def rpc(method, params):
            if method == "thread/list":
                return {"data": [meta]}
            self.assertEqual(method, "thread/items/list")
            cursor = int(params.get("cursor", 0))
            self.assertEqual((params["limit"], params["sortDirection"]), (16 if cursor else 4, "desc"))
            self.assertTrue(params["deferImages"])
            cursors.append(cursor)
            return {"data": pages[cursor], "nextCursor": str(cursor + 1)}

        m.rpc.call.side_effect = rpc
        self.assertEqual(await m.history.last_message_time(T), {"lastMessageAt": 9.001, "lastInputAt": 2.002})
        self.assertEqual(cursors, [0, 1, 2])
        pages[2] = []
        self.assertEqual(await m.history.last_message_time(T), {"lastMessageAt": 9.001, "lastInputAt": None})
        pages[0] = [{"item": reply}, {"item": user}, {"item": user, "startedAtMs": 500}]
        self.assertEqual(await m.history.last_message_time(T), {"lastMessageAt": None, "lastInputAt": None})
        pages[0] = [{"item": user, "startedAtMs": 7200}]
        self.assertEqual(await m.history.last_message_time(T), {"lastMessageAt": 7.2, "lastInputAt": 7.2})
        meta["recencyAt"] = 4
        pages[0] = [{"item": reply, "completedAtMs": 9001}]
        cursors.clear()
        self.assertEqual(await m.history.last_message_time(T), {"lastMessageAt": 9.001, "lastInputAt": None})
        self.assertEqual(cursors, [0])
        self.assertNotIn(T, m.states)

    async def test_catalog_drops_page_when_rpc_is_replaced_before_epoch_publication(self):
        from unittest.mock import AsyncMock

        manager = self.manager()
        original = manager.rpc

        async def replace(*args):
            manager.rpc = AsyncMock()
            return {"data": [metadata(T)], "nextCursor": None}

        original.call.side_effect = replace
        with self.assertRaises(Conflict):
            await manager.saved_threads(None, "")
        original.call.assert_awaited_once()
        self.assertEqual(original.call.call_args.args[0], "thread/list")
        manager.rpc.call.assert_not_called()
        self.assertFalse(manager.states)

    async def test_saved_list_only_current_account_passive_roots_and_search(self):
        m = self.manager()
        saved = metadata("saved", {"type": "notLoaded"})
        child = metadata("child", {"type": "notLoaded"}) | {"parentThreadId": "saved"}
        ephemeral = metadata("ephemeral", {"type": "notLoaded"}) | {"ephemeral": True}
        m.rpc.call.return_value = {
            "data": [saved, child, ephemeral, metadata("active")],
            "nextCursor": "next",
        }
        result = await m.saved_threads("page1", "example")
        self.assertEqual([t["id"] for t in result["threads"]], ["saved", "active"])
        self.assertTrue(all(t["status"] == "notLoaded" and not t["canSend"] for t in result["threads"]))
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
        directory = await m.saved_threads(None, "")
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
        page = await m.history.transcript(OTHER, None)
        self.assertEqual(page["turns"][0]["items"][0]["text"], "Fixture")
        self.assertEqual(page["turns"][0]["durationMs"], 330000)
        self.assertEqual(page["turns"][0]["completedAt"], 1330)
        item = await m.history.item_content(OTHER, "cold-turn", "msg", "text", 0)
        self.assertEqual(item["text"], "Fixture")
        from codex_rc.history_search import HistorySearch

        matches = await HistorySearch(m).page(OTHER, "fixture", None)
        self.assertEqual(matches["matches"][0]["itemId"], "msg")
        self.assertEqual(set(m.states), {T})
        with self.assertRaises(KeyError):
            await m.send_message(OTHER, "Must not send", None)
        before = len(calls)
        with self.assertRaises(KeyError):
            await m.history.transcript("outside", None)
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
        self.assertTrue(params["excludeTurns"])
        self.assertEqual(
            params["initialTurnsPage"], {"limit": 1, "itemsView": "notLoaded", "sortDirection": "desc"}
        )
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
