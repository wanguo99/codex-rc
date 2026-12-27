"""Release one synthetic subscription without waking an unloaded thread."""

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from codex_rc.domain import Conflict
from codex_rc.rpc import RpcError
from codex_rc.sessions import SessionManager
from test_commercial_runtime_events import approval
from test_commercial_runtime_scan import Native
from test_sessions import OTHER, T, metadata


class PlanReleaseScanTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        manager = self.manager = SessionManager()
        self.addCleanup(manager.reset_scan)
        self.native = manager.rpc = Native()
        manager.connected = True
        await manager.scan()
        self.state = manager.require(T)
        self.native.attached.clear()

    async def test_only_selected_thread_waits_without_sending_or_marking_scan_unhealthy(self):
        m = self.manager
        previous = m.catalog_revision
        with (
            patch.object(self.native, "call", new_callable=AsyncMock) as call,
            patch.object(self.native, "request", new_callable=AsyncMock) as request,
        ):
            m.begin_plan_release(self.state)
            self.assertGreater(m.catalog_revision, previous)
            summary = next(row for row in m.state()["threads"] if row["id"] == T)
            self.assertTrue(summary["planReleasePending"])
            self.assertIn("卸载", summary["attachNote"])
            self.assertIn("其他终端", summary["attachNote"])
            self.assertIn("恢复会话", summary["attachNote"])
            self.assertIn("75 秒", summary["attachNote"])
            self.assertFalse(summary["attached"] or summary["canSend"])
            self.assertTrue(self.state.idle_plan_release)
            self.assertFalse(self.state.facts().direct_input_ready)
            self.assertTrue(m.require(OTHER).summary()["canSend"])
            self.assertFalse(m.require(OTHER).summary()["planReleasePending"])
            self.assertFalse(m.attachment_pending(await m.read_scope(T)))
            await m.attach(self.state)
            with self.assertRaises(Conflict):
                await m.attach(self.state, strict=True)
            with self.assertRaises(Conflict):
                await m.resume_saved(T)
            with self.assertRaises(Conflict):
                await m.send_message(T, "fixture", None)
            with self.assertRaises(Conflict):
                m.begin_plan_release(self.state)
            call.assert_not_awaited()
            request.assert_not_awaited()
        for _ in range(2):
            outcome = await m.scan()
            self.assertEqual(outcome["unreadable"], 0)
            self.assertFalse(m.scan_health.stale)
            self.assertTrue(m.plan_release_pending(T))
        self.assertEqual(self.native.attached, [])

    async def test_explicit_refusal_restores_only_the_same_subscription(self):
        m = self.manager
        m.begin_plan_release(self.state)
        m.cancel_plan_release(self.state)
        self.assertTrue(self.state.attached)
        self.assertFalse(self.state.idle_plan_release)
        self.assertTrue(self.state.summary()["canSend"])
        self.assertEqual(self.state.summary()["attachNote"], "")
        self.assertFalse(m.plan_release_pending(T))
        await m.scan()
        self.assertEqual(self.native.attached, [])
        m.begin_plan_release(self.state)
        m.event({"method": "thread/closed", "params": {"threadId": T}}, 1)
        m.cancel_plan_release(self.state)
        self.assertNotIn(T, m.states)
        self.assertFalse(self.state.attached)

    async def test_busy_pending_and_unverified_states_cannot_begin_a_release(self):
        m = self.manager
        self.state.active_turn = "live"
        with self.assertRaises(Conflict):
            m.begin_plan_release(self.state)
        self.state.active_turn = None
        m.verified.discard(T)
        with self.assertRaises(Conflict):
            m.begin_plan_release(self.state)
        m.verified.add(T)
        m.event(approval(), 1)
        with self.assertRaises(Conflict):
            m.begin_plan_release(self.state)
        self.assertTrue(self.state.attached)
        self.assertTrue(self.state.pending)

    async def test_scan_confirms_unload_without_close_event_and_only_explicit_resume_wakes_history(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        rpc.loaded[None] = {"data": [OTHER]}
        rpc.catalog[None] = {"data": [metadata(OTHER)]}
        self.assertEqual((await m.scan())["removed"], 1)
        self.assertNotIn(T, m.states)
        self.assertFalse(m.plan_release_pending(T))
        await m.scan()
        self.assertEqual(rpc.attached, [])
        rpc.catalog[None] = {"data": [metadata(status={"type": "notLoaded"})]}
        restored = await m.resume_saved(T)
        self.assertTrue(restored["thread"]["attached"])
        self.assertFalse(restored["thread"]["planReleasePending"])
        self.assertEqual(rpc.attached, [T])

    async def test_timeout_rechecks_loaded_state_instead_of_waking_not_loaded_history(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        with patch("codex_rc.session_scan.monotonic", return_value=self.state.plan_release_until + 1):
            rpc.read[T] = {"thread": metadata(status={"type": "notLoaded"})}
            await m.scan()
        self.assertNotIn(T, m.states)
        self.assertFalse(m.plan_release_pending(T))
        self.assertEqual(rpc.attached, [])

    async def test_catalog_gap_cannot_end_release_while_native_still_lists_loaded_id(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        with patch.dict(rpc.catalog, {None: {"data": [metadata(OTHER)]}}):
            for _ in range(2):
                await m.scan()
                self.assertNotIn(T, m.states)
                self.assertNotIn(T, m.verified)
                self.assertTrue(m.require(OTHER).attached)
                self.assertTrue(m.plan_release_pending(T))
                with self.assertRaises(Conflict):
                    await m.resume_saved(T)
        await m.scan()
        self.assertEqual(m.require(T).plan_release_until, self.state.plan_release_until)
        self.assertFalse(m.require(T).attached)
        self.assertEqual(rpc.attached, [])

    async def test_expired_release_after_catalog_gap_requires_verified_loaded_root(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        with patch("codex_rc.session_scan.monotonic", return_value=self.state.plan_release_until + 1):
            with patch.dict(rpc.catalog, {None: {"data": [metadata(OTHER)]}}):
                await m.scan()
            with patch.dict(rpc.read, {T: {"thread": dict(metadata(), ephemeral=True)}}):
                await m.scan()
            self.assertNotIn(T, m.states)
            self.assertTrue(m.plan_release_pending(T))
            self.assertEqual(rpc.attached, [])
            await m.scan()
        self.assertFalse(m.plan_release_pending(T))
        self.assertTrue(m.require(T).attached)
        self.assertEqual(rpc.attached, [T])

    async def test_positive_not_loaded_retires_catalog_gap_hint_without_reattaching(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        with patch.dict(rpc.catalog, {None: {"data": [metadata(OTHER)]}}):
            await m.scan()
        self.assertTrue(m.plan_release_pending(T))
        rpc.read[T] = {"thread": metadata(status={"type": "notLoaded"})}
        await m.scan()
        self.assertFalse(m.plan_release_pending(T))
        self.assertNotIn(T, m.states)
        self.assertEqual(rpc.attached, [])

    async def test_other_client_still_holds_idle_thread_after_timeout(self):
        m, rpc = self.manager, self.native
        with patch("codex_rc.sessions.monotonic", return_value=1000):
            m.begin_plan_release(self.state)
        with patch("codex_rc.session_scan.monotonic", return_value=1074.99):
            await m.scan()
        self.assertTrue(m.plan_release_pending(T))
        self.assertEqual(rpc.attached, [])
        with patch("codex_rc.session_scan.monotonic", return_value=1075):
            await m.scan()
        await m.scan()
        self.assertEqual(rpc.attached, [T])
        self.assertTrue(m.require(T).attached)
        self.assertFalse(m.plan_release_pending(T))

    async def test_new_work_resumes_monitoring_only_after_a_verified_loaded_scan(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        rpc.read[T] = {"thread": metadata(status={"type": "active", "activeFlags": []})}
        await m.scan()
        self.assertTrue(m.require(T).attached)
        self.assertFalse(m.plan_release_pending(T))
        self.assertEqual(rpc.attached, [T])

    async def test_interaction_during_wait_rejoins_without_answering(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        m.event(approval(), 1)
        self.assertEqual(rpc.attached, [])
        self.assertFalse(self.state.idle_plan_release)
        self.assertTrue(m.scan_wakeup.is_set())
        await m.scan()
        self.assertEqual(rpc.attached, [T])
        self.assertTrue(self.state.attached)
        self.assertEqual(len(self.state.pending), 1)
        self.assertFalse(next(iter(self.state.pending.values())).submitted)

    async def test_waiting_child_recovers_its_parent_before_approval_replay(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        child = metadata("child", {"type": "active", "activeFlags": ["waitingOnApproval"]})
        child["source"] = {"subAgent": {"thread_spawn": {"parent_thread_id": T, "depth": 1}}}
        rpc.loaded[None]["data"].append("child")
        rpc.catalog[None]["data"].append(child)
        rpc.read["child"] = {"thread": child}
        await m.scan()
        self.assertEqual(rpc.attached, [T, "child"])
        self.assertTrue(self.state.attached)
        self.assertNotIn("child", m.states)
        self.assertIn("child", self.state.waiting_children)

    async def test_earlier_scan_cannot_undo_release_and_close_wins_over_inflight_read(self):
        m, rpc = self.manager, self.native
        rpc.read[T] = {"thread": metadata(status={"type": "active", "activeFlags": []})}
        for release in (True, False):
            rpc.pause = asyncio.Event()
            rpc.reading.clear()
            scan = asyncio.create_task(m.scan())
            try:
                await asyncio.wait_for(rpc.reading.wait(), 1)
                if release:
                    m.begin_plan_release(self.state)
                else:
                    m.event({"method": "thread/closed", "params": {"threadId": T}}, 1)
            finally:
                rpc.pause.set()
                await scan
            self.assertEqual(rpc.attached, [])
            self.assertEqual(m.plan_release_pending(T), release)
        self.assertNotIn(T, m.states)

    async def miss_during_release(self):
        m, rpc = self.manager, self.native
        rpc.loaded[None] = {"data": [OTHER]}
        rpc.catalog[None] = {"data": [metadata(OTHER)]}
        rpc.pause = asyncio.Event()
        scan = asyncio.create_task(m.scan())
        try:
            await asyncio.wait_for(rpc.reading.wait(), 1)
            m.begin_plan_release(self.state)
        finally:
            rpc.pause.set()
            await scan
        self.assertNotIn(T, m.states)
        self.assertNotIn(T, m.verified)
        self.assertTrue(m.plan_release_pending(T))
        with self.assertRaises(Conflict):
            await m.resume_saved(T)

    async def test_older_missing_row_drops_data_but_cannot_end_new_release(self):
        m, rpc = self.manager, self.native
        await self.miss_during_release()
        rpc.loaded[None] = {"data": [T, OTHER]}
        rpc.catalog[None] = {"data": [metadata(T), metadata(OTHER)]}
        await m.scan()
        self.assertIsNot(m.require(T), self.state)
        self.assertEqual(m.require(T).plan_release_until, self.state.plan_release_until)
        self.assertFalse(m.require(T).attached)
        self.assertEqual(rpc.attached, [])

    async def test_fresh_absence_retires_release_hint_without_restoring_history(self):
        m, rpc = self.manager, self.native
        await self.miss_during_release()
        await m.scan()
        self.assertNotIn(T, m.states)
        self.assertFalse(m.plan_release_pending(T))
        self.assertEqual(rpc.attached, [])

    async def test_close_retires_only_the_hint_and_supersedes_an_older_loaded_result(self):
        m, rpc = self.manager, self.native
        await self.miss_during_release()
        rpc.loaded[None] = {"data": [T, OTHER]}
        rpc.catalog[None] = {"data": [metadata(T), metadata(OTHER)]}
        rpc.pause.clear()
        rpc.reading.clear()
        scan = asyncio.create_task(m.scan())
        try:
            await asyncio.wait_for(rpc.reading.wait(), 1)
            m.event({"method": "thread/closed", "params": {"threadId": T}}, 1)
        finally:
            rpc.pause.set()
            await scan
        self.assertNotIn(T, m.states)
        self.assertFalse(m.plan_release_pending(T))
        self.assertEqual(rpc.attached, [])

    async def test_manual_resume_rechecks_release_after_read(self):
        m, rpc = self.manager, self.native
        original = rpc.call

        async def release_during_read(method, params):
            result = await original(method, params)
            m.begin_plan_release(self.state)
            return result

        rpc.call = release_during_read
        with self.assertRaises(Conflict):
            await m.resume_saved(T)
        self.assertTrue(m.plan_release_pending(T))
        self.assertEqual(rpc.attached, [])

    async def test_stale_hint_retains_only_suppression_until_scan_or_account_change(self):
        m, rpc = self.manager, self.native
        m.begin_plan_release(self.state)
        deadline = self.state.plan_release_until
        rpc.read[T] = RpcError(-1, "fixture")
        with patch("codex_rc.sessions.STALE_HINT_SECONDS", 0):
            await m.scan()
            await asyncio.sleep(0.01)
        self.assertNotIn(T, m.states)
        self.assertTrue(m.plan_release_pending(T))
        with self.assertRaises(Conflict):
            await m.resume_saved(T)
        rpc.read[T] = {"thread": metadata()}
        await m.scan()
        replacement = m.require(T)
        self.assertIsNot(replacement, self.state)
        self.assertEqual(replacement.plan_release_until, deadline)
        m.cancel_plan_release(self.state)
        self.assertFalse(replacement.attached)
        self.assertEqual(rpc.attached, [])
        m.event({"method": "account/updated", "params": {}}, 1)
        self.assertFalse(m.plan_release_pending(T))
        self.assertFalse(m.states)
