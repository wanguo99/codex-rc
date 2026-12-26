"""Native Plan mode authorization, settings projection and notification ordering."""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from codex_rc.collaboration import require_mode
from codex_rc.domain import Conflict, ThreadState, UncertainOperation
from codex_rc.rpc import RpcError
from codex_rc.sessions import SessionManager
from codex_rc.usage import Usage
from codex_rc.workspaces import Workspaces


def settings(mode="default", *, model="example", effort="high", instructions=None):
    return {
        "model": model,
        "effort": effort,
        "collaborationMode": {
            "mode": mode,
            "settings": {
                "model": model,
                "reasoning_effort": effort,
                "developer_instructions": instructions,
            },
        },
    }


class CollaborationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.m = SessionManager()
        self.m.connected = self.m.synchronized = True
        self.m.rpc = AsyncMock()
        self.m.rpc.call.side_effect = self.call
        self.service = Usage(self.m)
        self.meta = {
            "id": "example",
            "source": "cli",
            "status": {"type": "idle"},
            "canAcceptDirectInput": True,
            "model": "example",
            "reasoningEffort": "high",
            "cwd": "/workspace",
        }
        self.state = ThreadState("example", dict(self.meta), attached=True)
        self.m.states["example"] = self.state
        self.m.verified.add("example")
        self.notify(settings())
        self.initial = self.state.collaboration.revision
        self.catalog = {"data": [{"mode": "default"}, {"mode": "plan", "reasoning_effort": "medium"}]}
        self.goal = None
        self.writes = []
        self.before_dispatch = lambda: None
        self.on_write = self.notify

    def notify(self, value, ident="example", seq=None):
        self.m.event(
            {
                "method": "thread/settings/updated",
                "params": {"threadId": ident, "threadSettings": value},
            },
            seq or self.m.last_seq + 1,
        )

    async def call(self, method, params, *, before_send=None):
        if before_send:
            self.before_dispatch()
            before_send()
        if method == "collaborationMode/list":
            return self.catalog
        if method == "thread/start":
            return {"thread": self.meta, "model": "example", "reasoningEffort": "high"}
        self.assertEqual(params["threadId"], "example")
        if method == "thread/read":
            self.assertIs(params["includeTurns"], False)
            return {"thread": self.meta}
        if method == "thread/goal/get":
            if isinstance(self.goal, Exception):
                raise self.goal
            return {"goal": self.goal}
        self.assertEqual(method, "thread/settings/update")
        self.writes.append(params)
        self.on_write(settings(params["collaborationMode"]["mode"], effort=self.meta["reasoningEffort"]))
        return {}

    async def switch(self, **kwargs):
        return await self.service.switch_mode("example", "plan", self.initial, **kwargs)

    async def test_before_and_after_reply_preserve_active_values_and_return_exact_revision(self):
        self.assertRegex(self.initial, r"^[0-9a-f]{32}$")
        receipt = Mock()
        first = await self.switch(before_send=receipt)
        receipt.assert_called_once_with()
        self.assertEqual(
            self.writes,
            [{"threadId": "example", "collaborationMode": settings("plan")["collaborationMode"]}],
        )
        self.assertNotEqual(first, self.initial)
        require_mode(self.state, "plan", first)
        with self.assertRaises(Conflict):
            await self.switch()
        self.on_write = lambda value: asyncio.get_running_loop().call_soon(self.notify, value)
        second = await self.service.switch_mode("example", "default", first)
        require_mode(self.state, "default", second)
        self.assertEqual(self.state.collaboration.switched_from, first)
        self.assertNotEqual(second, self.initial)
        self.notify(settings("plan"))
        self.assertIsNone(self.state.collaboration.switched_from)
        with self.assertRaises(Conflict):
            require_mode(self.state, "default", second)
        self.assertEqual(len(self.writes), 2)

    async def test_new_thread_can_choose_plan_without_guessing_default_or_resuming(self):
        self.m.states.clear()
        self.m.verified.clear()
        await Workspaces(self.m)._start_blank("/workspace", before_send=lambda: None)
        state = self.m.states["example"]
        self.m.created_here.clear()  # after the first ordinary turn
        observed = await self.service.collaboration("example")
        self.assertIsNone(observed["mode"])
        self.assertTrue(observed["supported"])
        revision = observed["revision"]
        with self.assertRaises(Conflict):
            await self.service.switch_mode("example", "default", revision)
        confirmed = await self.service.switch_mode("example", "plan", revision)
        self.assertEqual(state.summary()["modeRevision"], confirmed)
        self.assertEqual(state.summary()["collaborationMode"], "plan")
        self.assertEqual(len(self.writes), 1)

    async def test_resume_uses_outer_effort_and_replays_only_newer_events(self):
        self.state.attached = False
        resume = {
            "thread": self.meta,
            "initialTurnsPage": {"data": [], "nextCursor": None},
            "model": "example",
            "reasoningEffort": "high",
            "collaborationMode": settings("plan")["collaborationMode"],
        }

        async def request(method, params):
            self.assertEqual(method, "thread/resume")
            self.assertTrue(params["excludeTurns"])
            self.notify(settings(), seq=2)
            return resume, 3

        self.m.rpc.request.side_effect = request
        await self.m.attach(self.state, strict=True)
        self.assertEqual(self.state.summary()["collaborationMode"], "plan")
        self.assertTrue(self.state.summary()["modeRevision"])
        self.notify(settings(), seq=4)
        self.notify(settings("plan"), seq=3)
        self.assertEqual(self.state.summary()["collaborationMode"], "default")
        self.assertNotEqual(self.initial, self.state.summary()["modeRevision"])

    async def test_missing_or_unrecognized_instructions_are_not_overwritten(self):
        custom = settings()
        custom["collaborationMode"]["settings"]["developerInstructions"] = "private-fixture"
        for value in (
            {},
            custom,
            settings("unknown"),
            settings("plan", instructions="# Plan Mode (Conversational)\nprivate-fixture"),
            {**settings(), "model": "other"},
            {**settings(), "effort": "other"},
            {"collaborationMode": "plan"},
            "bad envelope",
        ):
            with self.subTest(value=value):
                self.notify(value)
                snapshot = await self.service.collaboration("example")
                self.assertFalse(snapshot["supported"])
                self.assertIsNone(snapshot["revision"])
                self.assertNotIn("private-fixture", repr(self.state))
                self.assertNotIn("developer_instructions", repr(self.state.summary()))
                with self.assertRaises(Conflict):
                    await self.switch()
        self.assertFalse(self.writes)

    async def test_catalog_is_connection_scoped_and_requires_both_modes(self):
        await self.service.collaboration("example")
        self.catalog = {"data": [{"mode": "plan"}]}
        self.assertTrue((await self.service.collaboration("example"))["supported"])
        self.assertEqual(self.m.rpc.call.await_count, 1)
        self.m.epoch = "another"
        self.assertFalse((await self.service.collaboration("example"))["supported"])
        with self.assertRaises(Conflict):
            await self.switch()
        self.assertFalse(self.writes)

    async def test_busy_pending_or_unverifiable_input_prevents_writes(self):
        for attr, value in (
            ("pending", {"id": object()}),
            ("async_pending", {"id": object()}),
            ("active_turn", "turn"),
            ("pending_uncertain", True),
            ("waiting_children", {"child"}),
            ("buffer", []),
            ("attached", False),
        ):
            with self.subTest(attr=attr), patch.object(self.state, attr, value), self.assertRaises(Conflict):
                await self.switch()
        for change in (
            {"status": {"type": "active"}},
            {"status": {"type": "idle", "activeFlags": ["waitingOnApproval"]}},
            {"canAcceptDirectInput": False},
            {"model": "different"},
            {"reasoningEffort": None},
            {"parentThreadId": "other"},
        ):
            with self.subTest(change=change), patch.dict(self.meta, change), self.assertRaises(Conflict):
                await self.switch()
        self.assertFalse(self.writes)

    async def test_active_goal_and_unexpected_goal_error_stop_switch_but_disabled_goals_do_not(self):
        self.goal = {"threadId": "example", "status": "active", "objective": "fixture"}
        with self.assertRaises(Conflict):
            await self.switch()
        self.goal = RpcError.from_wire({"code": -32600, "message": "unknown failure"})
        with self.assertRaises(RpcError):
            await self.switch()
        self.goal = RpcError.from_wire({"code": -32600, "message": "goals feature is disabled"})
        await self.switch()
        self.assertEqual(len(self.writes), 1)

    async def test_stale_proposal_or_existing_goal_never_exits_plan_for_a_create(self):
        first = await self.switch()
        self.state.proposals.restore("turn", {"id": "item", "type": "plan", "text": "fixture"})
        revision = self.state.proposals.revision

        async def leave(expected=revision):
            await self.service.switch_mode("example", "default", first, expected_proposal_revision=expected)

        with self.assertRaises(Conflict):
            await leave("stale")
        self.goal = {"threadId": "example", "status": "complete", "objective": "fixture"}
        with self.assertRaises(Conflict):
            await leave()
        self.goal = None
        self.before_dispatch = lambda: self.state.proposals.start("next", "new")
        with self.assertRaises(Conflict):
            await leave()
        self.assertEqual(len(self.writes), 1)

    async def test_revalidate_immediately_before_native_send(self):
        receipt = Mock()
        self.before_dispatch = lambda: self.m.event(
            {"method": "thread/goal/updated", "params": {"threadId": "example"}}, self.m.last_seq + 1
        )
        with self.assertRaises(Conflict):
            await self.switch(before_send=receipt)
        self.initial = self.state.collaboration.revision
        self.before_dispatch = lambda: self.notify(settings(model="updated"))
        with self.assertRaises(Conflict):
            await self.switch(before_send=receipt)
        receipt.assert_not_called()
        self.assertFalse(self.writes)

    async def test_newer_external_switch_does_not_become_the_local_receipt(self):
        def changed(value):
            self.notify(value)
            self.notify(settings())
            self.notify(value)

        self.on_write = changed
        with self.assertRaises(UncertainOperation):
            await self.switch()
        self.assertEqual(self.state.collaboration.mode, "plan")
        self.assertIsNone(self.state.collaboration.switched_from)
        self.assertEqual(len(self.writes), 1)

    async def test_scan_cannot_revive_an_old_mode_or_start_confirmation(self):
        first = await self.switch()
        second = await self.service.switch_mode("example", "default", first)
        self.state.update_metadata({**self.meta, "model": "different"})
        self.state.update_metadata(self.meta)
        with self.assertRaises(Conflict):
            require_mode(self.state, "default", second)
        self.assertIsNone(self.state.collaboration.switched_from)
        self.notify(settings())
        self.assertNotEqual(self.state.collaboration.revision, second)

    async def test_intervening_work_or_settings_expire_only_the_confirmation(self):
        for method, params in (
            ("thread/settings/updated", {"threadSettings": {**settings(), "serviceTier": "priority"}}),
            ("thread/goal/cleared", {}),
            ("turn/started", {"turn": {"id": "activity", "status": "inProgress", "items": []}}),
        ):
            with self.subTest(method=method):
                first = await self.service.switch_mode("example", "plan", self.state.collaboration.revision)
                second = await self.service.switch_mode("example", "default", first)
                self.assertEqual(self.state.collaboration.switched_from, first)
                self.state.apply({"method": method, "params": {"threadId": "example", **params}})
                self.assertIsNone(self.state.collaboration.switched_from)
                self.assertNotEqual(second, self.state.collaboration.revision)
                self.assertEqual(self.state.collaboration.mode, "default")

    async def test_goal_changes_during_write_do_not_authorize_the_next_operation(self):
        first = await self.switch()

        def interrupted(value):
            self.state.apply({"method": "thread/goal/cleared", "params": {"threadId": "example"}})
            self.notify(value)

        self.on_write = interrupted
        with self.assertRaises(UncertainOperation):
            await self.service.switch_mode("example", "default", first)
        self.assertIsNone(self.state.collaboration.switched_from)
        self.assertEqual(self.state.collaboration.mode, "default")

    async def test_authorization_failure_before_send_preserves_native_state(self):
        guard = Mock(side_effect=PermissionError)
        with self.assertRaises(PermissionError):
            await self.switch(before_send=guard)
        guard.assert_called_once_with()
        self.assertFalse(self.writes)
        self.assertIsNone(self.state.collaboration.notification)
        require_mode(self.state, "default", self.initial)

    async def test_lost_connection_after_send_requires_fresh_native_evidence(self):
        self.on_write = Mock(side_effect=ConnectionResetError)
        with self.assertRaises(UncertainOperation):
            await self.switch()
        self.assertIsNone(self.state.collaboration.notification)
        self.assertIsNone(self.state.collaboration.revision)
        self.assertFalse((await self.service.collaboration("example"))["supported"])
        self.assertEqual(len(self.writes), 1)

    async def test_missing_notification_invalidates_old_revision_and_never_replays(self):
        self.on_write = lambda value: self.notify(value, ident="other")
        with patch("codex_rc.usage.MODE_NOTIFICATION_SECONDS", 0.001), self.assertRaises(UncertainOperation):
            await self.switch()
        self.assertIsNone(self.state.summary()["modeRevision"])
        self.assertIsNone(self.state.summary()["collaborationMode"])
        with self.assertRaises(Conflict):
            await self.switch()
        self.assertEqual(len(self.writes), 1)
        self.notify(settings("plan"))
        self.assertEqual(self.state.summary()["collaborationMode"], "plan")
