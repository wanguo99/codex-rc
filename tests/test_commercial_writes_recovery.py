"""Live repair never repeats a native write or invents a successful outcome."""

import asyncio
from time import time
from unittest.mock import patch
from uuid import uuid4

from test_commercial_writes_receipts import WriteFixture
from test_sessions import APPROVAL, T


class RecoveryTests(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.journal = self.app.state.operation_journal

    async def send_decline(self):
        await self.attach()
        m = self.entry.manager
        m.event(
            {
                "id": 7,
                "method": APPROVAL,
                "params": {
                    "threadId": T,
                    "availableDecisions": ["decline"],
                    "command": "fixture",
                    "cwd": self.wire.cwd,
                },
            },
            m.last_seq + 1,
        )
        path = self.thread + "/interactions"
        item = (await self.a.get(path)).json()["pending"][0]
        body = self.body(contextVersion=item["contextVersion"], choice="decline")
        response = await self.a.post(path + "/" + item["key"] + "/responses", json=body)
        self.assertEqual(response.json()["state"], "awaiting_confirmation", response.text)
        return body

    def resolve(self):
        m = self.entry.manager
        m.event(
            {"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 7}}, m.last_seq + 1
        )

    def age(self, body, age=90):
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE central_operations SET updated_at=? WHERE operation_id=?",
                (time() - age, body["operationId"]),
            )

    async def test_online_audit_recovery_does_not_repeat_a_resume(self):
        with self.repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fail_confirm BEFORE INSERT ON audit WHEN NEW.outcome='confirmed'
                       BEGIN SELECT RAISE(ABORT,'synthetic failure'); END""")
        body = self.body()
        response = await self.a.post(self.thread + "/resume", json=body)
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.json()["nextAction"], "reconcile")
        with self.repo.db(write=True) as db:
            db.execute("DROP TRIGGER fail_confirm")
        path = self.record_path(body)
        self.assertEqual((await self.a.get(path)).json()["state"], "unknown")
        self.assertEqual((await self.a.post(self.thread + "/resume", json=body)).json()["state"], "unknown")
        self.assertEqual((await self.a.post(self.thread + "/resume", json=self.body())).status_code, 409)
        for _ in range(2):
            reviewed = (await self.a.post(path + "/review")).json()
            self.assertTrue(reviewed["reviewed"])
            self.assertEqual(reviewed["state"], "unknown")
        self.assertEqual(len(self.calls("thread/resume")), 1)
        with self.repo.db() as db:
            self.assertEqual(
                [
                    row[0]
                    for row in db.execute(
                        "SELECT outcome FROM audit WHERE operation_id=? ORDER BY id", (body["operationId"],)
                    )
                ],
                ["submitting", "unknown", "success"],
            )

    async def test_broken_audit_blocks_more_risky_writes_until_recovered(self):
        with self.repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fail_outcome BEFORE INSERT ON audit
                       WHEN NEW.outcome IN ('confirmed','unknown')
                       BEGIN SELECT RAISE(ABORT,'synthetic failure'); END""")
        first = await self.a.post(self.thread + "/resume", json=self.body())
        self.assertEqual(first.status_code, 503, first.text)
        another = await self.a.post(self.base + "/threads", json=self.body(cwd=self.wire.cwd))
        self.assertEqual(another.status_code, 503, another.text)
        self.assertFalse(self.calls("thread/start"))
        other = self.ids[1]
        second = await self.a.post(
            f"/api/v2/targets/{other}/threads/{T}/resume",
            json=self.body(connectionEpoch=self.runtime.active[other].manager.epoch),
        )
        self.assertEqual(second.status_code, 503, second.text)
        self.assertFalse(any(method == "thread/resume" for method, _ in self.wires["beta"].calls))
        with self.repo.db(write=True) as db:
            db.execute("DROP TRIGGER fail_outcome")
        result = await self.a.post(self.base + "/threads", json=self.body(cwd=self.wire.cwd))
        self.assertEqual(result.json()["state"], "confirmed", result.text)

    async def test_lost_and_late_resolution_keeps_review_separate(self):
        body = await self.send_decline()
        path = self.record_path(body)
        self.assertEqual((await self.a.post(path + "/review")).status_code, 409)
        self.age(body)
        self.assertEqual((await self.a.get(path)).json()["state"], "unknown")
        self.assertEqual((await self.a.post(path + "/review")).json()["state"], "unknown")
        self.resolve()
        late = (await self.a.get(path)).json()
        self.assertEqual((late["state"], late["reviewed"]), ("confirmed", True))
        self.assertEqual(len(self.wire.responses), 1)
        self.assertFalse(self.calls("turn/start"))

    async def test_disappeared_request_is_not_a_confirmation(self):
        body = await self.send_decline()
        self.entry.manager.states[T].pending.clear()
        self.age(body)
        self.resolve()
        self.assertEqual((await self.a.get(self.record_path(body))).json()["state"], "unknown")
        self.assertEqual(len(self.wire.responses), 1)

    async def test_resolved_callback_after_removing_same_request_is_authoritative(self):
        body = await self.send_decline()
        _, request = self.entry.manager.states[T].pending.popitem()
        # Native dispatch resolves the request first, then immediately signals
        # the operation while holding the original request object.
        self.journal.confirmed_interaction(self.target, request.operation_id)
        self.assertEqual((await self.a.get(self.record_path(body))).json()["state"], "confirmed")

    async def test_known_account_offline_unknown_cannot_be_reviewed(self):
        body = await self.send_decline()
        path = self.record_path(body)
        await self.runtime.stop(self.target)
        offline = await self.a.get(path)
        self.assertEqual(offline.json()["state"], "unknown")
        self.assertIsNone(offline.json()["threadId"])
        self.assertNotIn(T, offline.text)
        self.assertEqual((await self.a.post(path + "/review")).status_code, 404)
        self.assertEqual((await self.b.get(path)).status_code, 404)

    async def test_recognized_account_change_invalidates_current_epoch_for_writes_and_answers(self):
        body = await self.send_decline()
        original = self.wire.account_id
        self.wire.account_id = "changed-synthetic-account"
        denied = await self.a.get(self.record_path(body))
        self.assertEqual(denied.status_code, 404)
        unavailable = await self.a.get(self.thread + "/interactions")
        self.assertEqual(unavailable.status_code, 409)
        self.assertNotIn(T, unavailable.text)
        self.assertFalse(self.entry.manager.connected)
        self.wire.account_id = original
        refused = await self.a.post(self.base + "/threads", json=self.body(cwd=self.wire.cwd))
        self.assertEqual(refused.status_code, 409)
        self.assertFalse(self.calls("thread/start"))

    async def test_stale_executor_snapshot_can_never_settle_another_lease(self):
        body = await self.send_decline()
        self.age(body)
        stale = self.journal.recovery.candidates(self.target)
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE central_operations SET executor_id=? WHERE operation_id=?",
                (str(uuid4()), body["operationId"]),
            )
        await self.journal.writer.run(self.journal.recovery.settle, stale)
        with self.repo.db() as db:
            state = db.execute(
                "SELECT state FROM central_operations WHERE operation_id=?", (body["operationId"],)
            ).fetchone()[0]
        self.assertEqual(state, "awaiting_confirmation")

    async def test_background_sweep_uses_read_only_evidence_and_sends_nothing(self):
        body = await self.send_decline()
        self.age(body)
        recovery = self.journal.recovery
        task = asyncio.create_task(recovery.maintain())
        try:
            recovery.wake.set()
            async with asyncio.timeout(2):
                while True:
                    with self.repo.db() as db:
                        state = db.execute(
                            "SELECT state FROM central_operations WHERE operation_id=?",
                            (body["operationId"],),
                        ).fetchone()[0]
                    if state == "unknown":
                        break
                    await asyncio.sleep(0.005)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(len(self.wire.responses), 1)
        self.assertFalse(self.calls("turn/start"))

    async def test_stale_read_cannot_downgrade_terminal_result_or_replace_executor(self):
        body = await self.send_decline()
        self.age(body)
        stale = self.journal.recovery.candidates(self.target)
        self.assertTrue(stale)
        self.resolve()
        path = self.record_path(body)
        self.assertEqual((await self.a.get(path)).json()["state"], "confirmed")
        await self.journal.writer.run(self.journal.recovery.settle, stale)
        self.assertEqual((await self.a.get(path)).json()["state"], "confirmed")

    async def test_live_executor_cannot_expire_even_when_clock_moves(self):
        body = self.body()
        original = self.entry.rpc.call
        entered, release = asyncio.Event(), asyncio.Event()

        async def pause(method, *args, **kwargs):
            if method == "thread/name/set":
                entered.set()
                await release.wait()
            return await original(method, *args, **kwargs)

        payload = {**body, "name": "rename fixture"}
        with patch.object(self.entry.rpc, "call", pause):
            task = asyncio.create_task(self.a.post(self.thread + "/rename", json=payload))
            try:
                await asyncio.wait_for(entered.wait(), 3)
                self.age(body, 10**9)
                self.assertEqual((await self.a.get(self.record_path(body))).json()["state"], "submitting")
                self.assertEqual(
                    (await self.a.post(self.thread + "/rename", json=payload)).json()["state"], "submitting"
                )
            finally:
                release.set()
                result = await task
        self.assertEqual(result.json()["state"], "confirmed")
        self.assertEqual(len(self.calls("thread/name/set")), 1)

    async def test_no_time_based_reuse_after_31_days_or_clock_rollback(self):
        body = self.body(cwd=self.wire.cwd)
        path = self.base + "/threads"
        first = (await self.a.post(path, json=body)).json()
        self.age(body, 31 * 86400)
        await self.a.post(path, json=self.body(cwd=self.wire.cwd))
        for offset in (31 * 86400, -31 * 86400):
            with patch("codex_rc.central.operation_journal.time", return_value=time() + offset):
                result = (await self.a.post(path, json=body)).json()
                self.assertEqual(result["threadId"], first["threadId"])
                self.assertEqual(len(self.calls("thread/start")), 2)

    async def test_capacity_reserves_pending_ids_and_never_clears_existing_receipts(self):
        target = self.target
        with self.repo.db(write=True) as db:
            db.executemany(
                """INSERT INTO central_operations
                        (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at)
                        VALUES (?,?,?,?,'historical','resume','fixture','confirmed',1,1)""",
                (
                    (target, self.identity.workspace_id, self.identity.user_id, str(uuid4()))
                    for _ in range(9999)
                ),
            )
        batch = {
            "batchId": str(uuid4()),
            "connectionEpoch": self.epoch,
            "confirmed": True,
            "action": "archive",
            "items": [{"operationId": str(uuid4()), "threadId": name} for name in (T, "another")],
        }
        self.before_dispatch(await self.a.post(self.base + "/batch", json=batch), "WRITE_CAPACITY", 503)
        self.assertFalse(self.calls("thread/archive"))
        body = self.body()
        first = await self.a.post(self.thread + "/resume", json=body)
        self.assertEqual(first.json()["state"], "confirmed")
        self.before_dispatch(
            await self.a.post(self.thread + "/resume", json=self.body()), "WRITE_CAPACITY", 503
        )
        self.assertEqual((await self.a.post(self.thread + "/resume", json=body)).json(), first.json())
        self.assertEqual(len(self.calls("thread/resume")), 1)
        with self.repo.db() as db:
            self.assertEqual(self.journal.used(db, target), 10000)
