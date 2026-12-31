"""Only validated native steps can populate the scoped historical checklist."""

import asyncio
from unittest.mock import patch
from uuid import uuid4

from codex_rc.server import plan_history
from codex_rc.server.personal import personal_db
from codex_rc.usage import NativeAccountChanged
from test_commercial_writes_receipts import WriteFixture
from test_sessions import T, OTHER

STEPS = [{"step": "Check a private fixture document", "status": "completed"}]


class PlanHistoryTests(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.attach()
        self.path = self.thread + "/details?section=plan"
        self.history = self.runtime.thread_store.plans
        self.m = self.entry.manager
        self.m.require(T).active_turn = "first"

    def event(self, method="turn/plan/updated", **params):
        self.m.event({"method": method, "params": {"threadId": T, **params}}, self.m.last_seq + 1)

    async def reconnect(self):
        await self.runtime.stop(self.target)
        body = dict(method="password", password="fixture", operationId=str(uuid4()))
        response = await self.a.post(self.base + "/connect", json=body)
        self.assertEqual(response.status_code, 202, response.text)
        self.entry = self.runtime.active[self.target]
        await asyncio.wait_for(self.entry.verification_done.wait(), 3)
        self.assertTrue(self.entry.online)
        self.wire = self.wires["alpha"]
        self.m = self.entry.manager

    async def details(self):
        response = await self.a.get(self.path)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_restore_only_latest_native_steps_after_reconnect_without_resume(self):
        self.event(turnId="first", plan=[dict(STEPS[0], status="pending")])
        self.event(turnId="first", plan=STEPS)
        self.event(turnId="stale", plan=[])
        self.event(turnId="first", plan=[{"step": "bad", "status": "wrong"}])
        self.event(turnId="first", plan=[STEPS[0]] * 501)
        self.event(turnId="first", plan=STEPS, threadId=OTHER)
        await self.history.drain()
        live = await self.details()
        self.assertEqual(live["plan"], {"turnId": "first", "steps": STEPS})
        self.assertIn("500", live["planIssue"])
        self.assertGreater(live["planConfirmedAt"], 0)
        self.assertIsNone(live["lastPlan"])
        with personal_db(self.repo.path) as db:
            stored = db.execute("SELECT thread,confirmed_at,nonce,ciphertext FROM thread_plans").fetchall()
            self.assertEqual(len(stored), 1)
            self.assertEqual(stored[0][:2], (T, live["planConfirmedAt"]))
            self.assertNotIn(STEPS[0]["step"].encode(), stored[0][3])
        await self.reconnect()
        self.wire.calls.clear()
        old = await self.details()
        self.assertIsNone(old["plan"])
        self.assertIsNone(old["planIssue"])
        self.assertIsNone(old["thread"]["planReportId"])
        self.assertIsNone(old["planConfirmedAt"])
        self.assertEqual(old["lastPlan"], live["plan"])
        self.assertEqual(old["lastPlanConfirmedAt"], live["planConfirmedAt"])
        self.assertNotIn(T, self.m.states)
        self.assertFalse(self.calls("thread/resume"))
        self.assertFalse(self.calls("turn/start"))
        self.assertEqual((await self.b.get(self.path)).status_code, 404)
        other = self.path.replace(self.target, self.ids[1])
        self.assertIsNone((await self.a.get(other)).json()["lastPlan"])
        self.wire.account_id = "other-account"
        self.entry.usage.cache.clear()
        self.assertEqual((await self.a.get(self.path)).status_code, 409)
        self.assertFalse(self.m.connected)
        await self.reconnect()
        self.wire.account_id = "other-account"
        self.assertIsNone((await self.details())["lastPlan"])
        self.m.allowlist = frozenset({OTHER})
        self.assertEqual((await self.a.get(self.path)).status_code, 404)

    async def test_repeated_reports_and_unusable_replacements_preserve_the_last_large_plan(self):
        large = [dict(STEPS[0], step="测" * 4096)] + STEPS * 499
        self.event(turnId="first", plan=large)
        initial = await self.details()
        self.assertEqual(initial["plan"]["steps"], large)
        self.assertIsNone(initial["planIssue"])
        report = initial["thread"]["planReportId"]
        self.assertTrue(report)
        self.event(turnId="first", plan=large)
        repeat = await self.details()
        self.assertNotEqual(repeat["thread"]["planReportId"], report)
        self.assertEqual(repeat["thread"]["planRevision"], initial["thread"]["planRevision"])
        report = repeat["thread"]["planReportId"]
        for invalid, reason in [
            ([], "有效的阶段"),
            ([None], "阶段 1"),
            ([dict(STEPS[0], step=" ")], "阶段 1"),
            ([dict(STEPS[0], status="private")], "状态"),
            (STEPS + [dict(STEPS[0], step="x" * 4097)], "阶段 2 超过 4096"),
            ([large[0]] * 49, "200000"),
            (STEPS * 501, "500"),
        ]:
            self.event(turnId="first", plan=invalid)
            rejected = await self.details()
            self.assertNotEqual(rejected["thread"]["planReportId"], report)
            report = rejected["thread"]["planReportId"]
            self.assertIn(reason, rejected["planIssue"])
            self.assertNotIn("private", rejected["planIssue"])
            self.assertEqual(rejected["plan"], initial["plan"])
            self.assertEqual(rejected["planConfirmedAt"], repeat["planConfirmedAt"])
        self.event(turnId="other", plan=STEPS)
        self.assertEqual((await self.details())["thread"]["planReportId"], report)
        self.event(turnId="first", plan=large)
        self.assertIsNone((await self.details())["planIssue"])
        await self.history.drain()
        await self.reconnect()
        self.assertEqual((await self.details())["lastPlan"], initial["plan"])

    async def test_current_wins_and_prior_plan_time_survives_turn_change(self):
        self.event(turnId="first", plan=STEPS)
        at = (await self.details())["planConfirmedAt"]
        self.event("turn/started", turn={"id": "second", "status": "inProgress", "items": []})
        self.assertIsNone((await self.details())["thread"]["planReportId"])
        current = [{"step": "New verified steps", "status": "inProgress"}]
        self.event(turnId="second", plan=current)
        self.event(turnId="first", plan=[])
        snapshot = await self.details()
        self.assertEqual(snapshot["lastPlanConfirmedAt"], at)
        self.assertEqual(snapshot["lastPlan"]["steps"], STEPS)
        self.assertEqual(snapshot["plan"]["steps"], current)
        await self.history.drain()
        await self.reconnect()
        self.assertEqual((await self.details())["lastPlan"], snapshot["plan"])

    async def test_empty_update_keeps_snapshot_but_deletion_still_forbids_resurrection(self):
        self.event(turnId="first", plan=STEPS)
        await self.history.drain()
        before = await self.details()
        self.event(turnId="first", plan=[])
        await self.history.drain()
        self.assertEqual((await self.details())["plan"], before["plan"])
        self.assertEqual((await self.details())["planConfirmedAt"], before["planConfirmedAt"])
        scope = self.runtime.thread_store.scope(self.entry)
        await self.history.drain()
        old = await self.details()
        self.event("thread/deleted")
        await self.runtime.thread_cleanup.drain()
        await asyncio.to_thread(
            plan_history._save,
            self.repo.path,
            self.history.cipher,
            scope,
            T,
            (old["plan"], old["planConfirmedAt"]),
        )
        with personal_db(self.repo.path) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM thread_plans").fetchone())

    async def test_cold_restart_retains_plan_until_valid_replacement(self):
        self.event(turnId="first", plan=STEPS)
        await self.history.drain()
        previous = await self.details()
        await self.reconnect()
        self.runtime.thread_store.plans = plan_history.PlanHistory(self.runtime.thread_store)
        self.epoch = self.m.epoch
        await self.attach()
        self.m.require(T).active_turn = "next"
        self.event(turnId="next", plan=[])
        self.event(turnId="next", plan=[{"status": "pending", "step": ""}])
        restored = await self.details()
        self.assertIsNone(restored["plan"])
        self.assertEqual(restored["lastPlan"], previous["plan"])
        self.assertEqual(restored["lastPlanConfirmedAt"], previous["planConfirmedAt"])
        replacement = [{"step": "New plan", "status": "pending"}]
        self.event(turnId="next", plan=replacement)
        await self.runtime.thread_store.plans.drain()
        await self.reconnect()
        self.assertEqual((await self.details())["lastPlan"], {"turnId": "next", "steps": replacement})

    async def test_accountless_history_stays_in_epoch_memory(self):
        # The fixture has already attached under a verified account. A
        # switch to API key mode requires a new, explicitly connected epoch.
        self.wire.account_type = "apiKey"
        with self.assertRaises(NativeAccountChanged):
            await self.entry.usage.account_identity(fresh=True, allow_accountless=True)
        self.assertFalse(self.m.connected)
        await self.reconnect()
        self.assertNotEqual(self.epoch, self.m.epoch)
        self.epoch = self.m.epoch
        self.wire.account_type = "apiKey"
        await self.attach()
        self.m.require(T).active_turn = "first"
        self.assertEqual(await self.entry.usage.account_identity(allow_accountless=True), "apiKey")
        self.event(turnId="first", plan=STEPS)
        self.event("thread/closed")
        self.assertEqual((await self.details())["lastPlan"]["steps"], STEPS)
        with personal_db(self.repo.path) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM thread_plans").fetchone())
        await self.reconnect()
        self.assertIsNone((await self.details())["lastPlan"])

    async def test_corrupt_record_or_changed_configuration_returns_no_history(self):
        self.event(turnId="first", plan=STEPS)
        await self.history.drain()
        self.event("thread/archived")
        self.wire.archived.add(T)
        self.path += "&archived=true"
        self.assertEqual((await self.details())["lastPlan"]["steps"], STEPS)
        self.entry.thread_memory.plans.clear()
        with personal_db(self.repo.path) as db:
            db.execute("UPDATE thread_plans SET confirmed_at=1")
        self.assertIsNone((await self.details())["lastPlan"])
        with self.repo.db(write=True) as db:
            db.execute("UPDATE targets SET config_revision=config_revision+1 WHERE id=?", (self.target,))
        self.assertIsNone((await self.details())["lastPlan"])

    async def test_revoke_during_saved_lookup_never_returns_private_steps(self):
        self.event(turnId="first", plan=STEPS)
        await self.history.drain()
        await self.reconnect()
        before = self.entry.usage.account_identity

        async def blocked(**kwargs):
            result = await before(**kwargs)
            self.m.allowlist = frozenset({OTHER})
            return result

        with patch.object(self.entry.usage, "account_identity", side_effect=blocked):
            response = await self.a.get(self.path)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertNotIn(STEPS[0]["step"], response.text)

    async def test_steps_immediately_after_target_rename_use_the_new_configuration(self):
        self.event(turnId="first", plan=STEPS)
        await self.history.drain()
        response = await self.a.patch(self.base, json=dict(label="Renamed fixture", expectedRevision=1))
        self.assertEqual(response.status_code, 200, response.text)
        updated = [dict(STEPS[0], step="After rename")]
        self.event(turnId="first", plan=updated)
        await self.history.drain()
        await self.reconnect()
        self.assertEqual((await self.details())["lastPlan"]["steps"], updated)
