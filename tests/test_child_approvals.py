"""A second native client can see approvals without exposing child sessions."""

import json
import unittest
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from central_catalog_fixture import CatalogFixture
from codex_rc.domain import Conflict, PERMISSION, QUESTION
from codex_rc.sessions import SessionManager
from test_commercial_runtime_events import approval, resolved, until
from test_commercial_runtime_scan import Native
from test_sessions import OTHER, T, metadata


def spawned(ident=OTHER, parent=T, *, waiting=False, depth=1):
    flags = ["waitingOnApproval"] if waiting else []
    return {
        **metadata(ident, {"type": "active", "activeFlags": flags}),
        "source": {"subAgent": {"thread_spawn": {"parent_thread_id": parent, "depth": depth}}},
        "parentThreadId": parent,
        "canAcceptDirectInput": False,
    }


def child_request(ident=OTHER, method=None, number=7, **params):
    msg = approval()
    msg["id"] = number
    msg["params"].update(threadId=ident, **params)
    if method:
        msg["method"] = method
    return msg


def child_resolved(ident=OTHER, number=7):
    msg = resolved()
    msg["params"].update(threadId=ident, requestId=number)
    return msg


class ChildNative(Native):
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.catalog_calls = []
        self.replay = None
        self.before_response = None
        self.before_resume = None
        self.responses = []
        self.populate(spawned())

    def populate(self, *children):
        rows = [metadata(), *children]
        self.catalog[None] = {"data": rows}
        self.read = {row["id"]: {"thread": row} for row in rows}
        self.loaded[None] = {"data": list(self.read)}

    async def call(self, method, params):
        if method == "thread/list":
            self.catalog_calls.append(params.copy())
            assert params["currentAccountOnly"] and not params["archived"]
            ids = params["includedThreadIds"]
            return {
                "data": [
                    row
                    for row in self.catalog[None]["data"]
                    if row["id"] in ids and (row["id"] == T or "subAgentThreadSpawn" in params["sourceKinds"])
                ]
            }
        return await super().call(method, params)

    async def request(self, method, params, *, before_send=None):
        if method == "thread/resume" and params["threadId"] != T and self.before_resume:
            self.before_resume()
        result = await super().request(method, params, before_send=before_send)
        if method == "thread/resume" and params["threadId"] != T:
            assert params == {"threadId": params["threadId"], "excludeTurns": True}
            if self.replay:
                self.manager.event(self.replay, self.manager.last_seq + 1)
        return result

    async def respond(self, ident, payload, *, before_send):
        if self.before_response:
            self.before_response()
        before_send()
        self.responses.append((ident, payload))


class ChildApprovalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager = SessionManager()
        self.manager.connected = True
        self.native = self.manager.rpc = ChildNative(self.manager)

    def event(self, msg):
        self.manager.event(msg, self.manager.last_seq + 1)

    async def test_live_child_is_not_a_chat_and_only_real_approvals_reach_parent(self):
        m = self.manager
        await m.scan()
        self.assertEqual(m.verified, {T})
        self.assertEqual(self.native.attached, [T])
        self.assertNotIn("subAgentThreadSpawn", m.saved_params()["sourceKinds"])
        self.event(child_request(method=QUESTION))
        self.event({"method": "item/agentMessage/delta", "params": {"threadId": OTHER, "delta": "private"}})
        state = m.require(T)
        self.assertFalse(state.pending or state.turns)
        self.event(child_request())
        self.event(child_request())
        (card,) = state.public_pending()
        self.assertEqual(card["approvalSource"], "subAgent")
        self.assertIn("子代理", card["title"])
        (summary,) = m.state()["threads"]
        self.assertEqual(summary["id"], T)
        self.assertEqual(summary["pendingKeys"], [card["key"]])
        self.assertTrue(summary["needsAttention"] and summary["blockingAttention"])
        with self.assertRaises(KeyError):
            m.require(OTHER)
        self.event(child_resolved())
        self.assertFalse(state.summary()["needsAttention"])
        self.assertFalse(self.native.responses)

    async def test_missed_request_replayed_only_when_verified_live_and_waiting(self):
        m, native = self.manager, self.native
        await m.scan()
        native.populate(spawned("new-child", waiting=True))
        m.scan_wakeup.clear()
        native.replay = child_request("new-child")
        self.event(native.replay)
        self.assertFalse(m.require(T).pending)
        self.assertTrue(m.scan_wakeup.is_set())
        await m.scan()
        self.assertEqual(native.attached, [T, "new-child"])
        (card,) = m.require(T).public_pending()
        await m.scan()
        self.assertEqual(native.attached, [T, "new-child"])
        self.assertEqual(m.require(T).summary()["pendingKeys"], [card["key"]])
        self.assertFalse(native.responses)

    async def test_native_resolution_does_not_cross_siblings_or_parent(self):
        self.native.populate(spawned(), spawned("sibling"))
        await self.manager.scan()
        self.event(approval())
        self.event(child_request())
        self.event(child_request("sibling", PERMISSION, permissions={"network": {"enabled": True}}))
        state = self.manager.require(T)
        root, child, sibling = state.pending
        self.event(child_resolved())
        self.assertEqual(list(state.pending), [root, sibling])
        self.event(resolved())
        self.assertEqual(list(state.pending), [sibling])
        self.event(child_resolved("sibling"))
        self.assertFalse(state.pending)

    async def test_send_and_terminal_race_recheck_exact_child_and_request(self):
        m, native = self.manager, self.native
        native.populate(spawned(waiting=True))
        native.replay = child_request(number=42)
        await m.scan()
        (key,) = m.require(T).pending
        m.on_resolved = Mock()
        await m.answer(T, key, "decline", None, "operation")
        self.assertEqual(native.responses, [(42, {"decision": "decline"})])
        self.event(child_resolved(number=42))
        m.on_resolved.assert_called_once_with("operation")
        self.event(child_request(number=43))
        (next_key,) = m.require(T).pending
        native.before_response = lambda: self.event(child_resolved(number=43))
        with self.assertRaises(Conflict):
            await m.answer(T, next_key, "decline", None)
        self.assertEqual(len(native.responses), 1)

    async def test_unverified_paths_are_not_projected(self):
        for row in [
            spawned(parent="missing"),
            spawned(parent=OTHER),
            dict(spawned(), parentThreadId="different"),
            dict(spawned(), attachedToThreadId=T),
            dict(spawned(), ephemeral=True),
            dict(spawned(), status={"type": "notLoaded"}),
            dict(spawned(), source={"subAgent": "review"}),
            dict(spawned(), source="cli"),
            dict(spawned(), source={"subAgent": {"thread_spawn": None}}),
        ]:
            with self.subTest(row=row):
                self.native.populate(row)
                await self.manager.scan()
                self.event(child_request())
                self.assertFalse(self.manager.require(T).pending)
        self.native.populate(spawned(waiting=True))
        self.manager.allowlist = frozenset({T})
        await self.manager.scan()
        self.event(child_request())
        self.assertFalse(self.manager.require(T).pending)
        self.assertEqual(self.native.attached, [T])

    async def test_path_removal_invalidates_projected_approval(self):
        m, native = self.manager, self.native
        native.populate(spawned(), spawned("nested", OTHER, waiting=True, depth=2))
        native.replay = child_request("nested")
        await m.scan()
        (key,) = m.require(T).pending
        native.populate(spawned("nested", OTHER, waiting=True, depth=2))
        with self.assertRaises(Conflict):
            await m.answer(T, key, "decline", None)
        await m.scan()
        self.assertFalse(m.require(T).pending or native.responses)
        self.event(child_request("nested"))
        self.assertFalse(m.require(T).pending)

    async def test_no_resume_when_terminal_has_already_resolved_or_unloaded_the_child(self):
        m, native = self.manager, self.native
        native.populate(spawned(waiting=True))
        native.before_resume = lambda: self.event(child_resolved())
        await m.scan()
        self.assertEqual(native.attached, [T])
        self.assertFalse(m.require(T).summary()["needsAttention"])
        native.before_resume = lambda: self.event({"method": "thread/closed", "params": {"threadId": OTHER}})
        await m.scan()
        self.assertFalse(m.require(T).summary()["needsAttention"])
        self.event(child_request())
        self.assertFalse(m.require(T).pending)
        self.assertEqual(native.attached, [T])

    async def test_no_synthetic_request_from_flags_and_no_retry_storm(self):
        m, native = self.manager, self.native
        native.populate(spawned(waiting=True))
        await m.scan()
        state = m.require(T)
        self.assertTrue(state.summary()["pendingUncertain"])
        self.assertFalse(state.public_pending())
        await m.scan()
        self.assertEqual(native.attached, [T, OTHER])
        self.event(child_request())
        self.assertFalse(state.summary()["pendingUncertain"])
        self.event(
            {"method": "thread/status/changed", "params": {"threadId": OTHER, "status": {"type": "idle"}}}
        )
        self.assertEqual(len(state.pending), 1)
        self.event(child_resolved())
        self.assertFalse(state.summary()["needsAttention"])

    async def test_child_read_with_mismatched_parent_or_inactive_status_cannot_rejoin(self):
        m, native = self.manager, self.native
        for row in (
            spawned(parent="foreign", waiting=True),
            spawned(),
            dict(spawned(), status={"type": "notLoaded"}),
        ):
            native.populate(spawned(waiting=True))
            native.read[OTHER] = {"thread": row}
            await m.scan()
            self.assertFalse(m.scan_health.stale)
            self.assertFalse(m.require(T).pending)
        self.assertEqual(native.attached, [T])

    async def test_file_context_stays_with_native_source_even_with_same_turn_and_item(self):
        m, native = self.manager, self.native
        await m.scan()
        state = m.require(T)

        def patch(diff):
            return {
                "type": "fileChange",
                "id": "file",
                "changes": [{"path": "file", "kind": {"type": "update"}, "diff": diff}],
            }

        state.remember_approval_item("turn", patch("root-only"))
        for ident in (T, OTHER):
            self.event(child_request(ident, "item/fileChange/requestApproval", itemId="file"))
        root, child = state.public_pending()
        self.assertIn("root-only", root["diff"])
        self.assertTrue(child["contextIncomplete"])
        native.call = AsyncMock(return_value={"data": [{"turnId": "turn", "item": patch("child-only")}]})
        await m.recover_approval_contexts(state)
        native.call.assert_awaited_once_with(
            "thread/items/read", {"threadId": OTHER, "turnId": "turn", "itemIds": ["file"]}, timeout=2
        )
        root, child = state.public_pending()
        self.assertIn("root-only", root["diff"])
        self.assertIn("child-only", child["diff"])
        self.event(
            {
                "method": "item/fileChange/patchUpdated",
                "params": {
                    "threadId": OTHER,
                    "turnId": "turn",
                    "itemId": "file",
                    "changes": patch("new-child-only")["changes"],
                },
            }
        )
        root, child = state.public_pending()
        self.assertIn("root-only", root["diff"])
        self.assertIn("new-child-only", child["diff"])
        self.assertFalse(state.turns)

    async def test_context_and_request_retired_on_account_change(self):
        m, native = self.manager, self.native
        native.populate(spawned(waiting=True))
        native.replay = child_request()
        await m.scan()
        (key,) = m.require(T).pending
        native.before_response = lambda: self.event({"method": "account/updated", "params": {}})
        with self.assertRaises(Conflict):
            await m.answer(T, key, "decline", None)
        self.assertFalse(m.child_approvals.paths or m.states or native.responses)


class ChildApprovalApiTests(CatalogFixture):
    async def test_replay_and_signed_response_bound_to_target_root_and_native_child(self):
        wire = self.wires["alpha"]
        wire.relationships[OTHER] = spawned(waiting=True)
        wire.replays[OTHER] = [child_request(number=17)]
        target, other = self.ids
        base = f"/api/v2/targets/{target}"
        manager = self.runtime.active[target].manager
        self.assertEqual((await self.a.post(base + "/scan", json={})).status_code, 200)
        await until(lambda: manager.states[T].pending)
        (index,) = (await self.a.get(base + "/pending")).json()["items"]
        self.assertEqual(index["threadId"], T)
        self.assertNotIn("fixture", json.dumps(index))
        self.assertEqual((await self.b.get(base + "/pending")).status_code, 404)
        self.assertEqual((await self.a.get(base + f"/threads/{OTHER}/interactions")).status_code, 404)
        self.assertFalse((await self.a.get(f"/api/v2/targets/{other}/pending")).json()["items"])
        interactions = base + f"/threads/{T}/interactions"
        (item,) = (await self.a.get(interactions)).json()["pending"]
        self.assertEqual(item["approvalSource"], "subAgent")
        self.assertEqual(index["pendingKeys"], [item["key"]])
        self.assertNotIn(OTHER, json.dumps(item))
        body = {
            "connectionEpoch": manager.epoch,
            "operationId": str(uuid4()),
            "choice": "decline",
            "contextVersion": item["contextVersion"],
        }
        url = interactions + "/" + item["key"] + "/responses"
        changed = child_request(number=17, command="printf changed")
        await wire.q.put(json.dumps(changed))
        await until(lambda: manager.states[T].pending[item["key"]].params["command"] == "printf changed")
        self.assertEqual((await self.a.post(url, json=body)).status_code, 409)
        self.assertFalse(wire.responses)
        (new,) = (await self.a.get(interactions)).json()["pending"]
        self.assertNotEqual(item["contextVersion"], new["contextVersion"])
        body.update(operationId=str(uuid4()), contextVersion=new["contextVersion"])
        response = await self.a.post(url, json=body)
        self.assertEqual(response.json()["state"], "awaiting_confirmation")
        wire.relationships[OTHER] = spawned()
        wire.replays.clear()
        await wire.q.put(json.dumps(child_resolved(number=17)))
        await until(lambda: not manager.states[T].pending)
        self.assertFalse((await self.a.get(base + "/pending")).json()["items"])
        self.assertEqual(wire.responses, [{"id": 17, "result": {"decision": "decline"}}])
        self.assertFalse(self.wires["beta"].responses)
