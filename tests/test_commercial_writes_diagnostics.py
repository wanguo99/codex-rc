"""Owner diagnostics use synthetic scan data and disclose no journal objects."""

import asyncio
from time import time
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from browser_client import AsyncBrowserClient, login_cookie
from test_commercial_writes_receipts import WriteFixture
from test_sessions import T


class DiagnosticsTests(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.path = "/api/v2/diagnostics"
        self.scan = {
            "epoch": self.epoch,
            "lastSuccessAt": None,
            "stale": True,
            "staleSince": None,
            "consecutiveFailures": 0,
            "errorCode": None,
            "nextRetryAt": None,
            "degraded": False,
        }

        self.scans = {self.target: self.scan}

        def scan(owner, target):
            self.assertEqual(owner.user_id, self.identity.user_id)
            return self.scans.get(target)

        mocked = patch.object(self.runtime, "scan_diagnostics", scan, create=True)
        mocked.start()
        self.addCleanup(mocked.stop)

    async def snapshot(self):
        response = await self.a.get(self.path)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn(T, response.text)
        self.assertNotIn(self.wire.account_id, response.text)
        self.assertNotIn(self.identity.user_id, response.text)
        self.assertEqual(response.json()["inFlightReads"], 0)
        return {t["targetId"]: t for t in response.json()["targets"]}

    async def test_scan_never_invents_success_and_private_capacity_is_target_scoped(self):
        initial = await self.snapshot()
        self.assertEqual(initial[self.target]["scan"], self.scan)
        self.assertIsNone(initial[self.ids[1]]["scan"])
        self.assertFalse((await self.b.get(self.path)).json()["targets"])
        self.assertNotIn("operations", (await self.a.get("/api/v2/health/ready")).text)
        self.assertNotIn("scan", (await self.a.get("/api/v2/health/live")).text)
        self.scan.update(
            lastSuccessAt=100,
            staleSince=105,
            consecutiveFailures=1,
            errorCode="invalid_response",
            degraded=True,
        )
        self.wire.fail_create = True
        body = self.body(cwd=self.wire.cwd)
        self.assertEqual((await self.a.post(self.base + "/threads", json=body)).json()["state"], "unknown")
        data = await self.snapshot()
        record = data[self.target]["operations"]
        self.assertEqual(data[self.target]["scan"], self.scan)
        self.assertEqual((record["used"], record["remaining"], record["limit"]), (1, 9999, 10000))
        self.assertEqual((record["submitting"], record["awaitingConfirmation"], record["unknown"]), (0, 0, 1))
        self.assertGreaterEqual(record["oldestUnresolvedSeconds"], 0)
        self.assertEqual(data[self.ids[1]]["operations"]["used"], 0)
        self.assertNotIn(body["operationId"], str(data))
        await self.a.post(self.record_path(body) + "/review")
        reviewed = (await self.snapshot())[self.target]["operations"]
        self.assertEqual((reviewed["used"], reviewed["unknown"]), (1, 0))
        self.assertIsNone(reviewed["oldestUnresolvedSeconds"])

    async def test_changed_identity_never_shows_previous_unresolved_counts(self):
        self.wire.fail_create = True
        await self.a.post(self.base + "/threads", json=self.body(cwd=self.wire.cwd))
        self.wire.account_id = "another-synthetic-account"
        data = await self.snapshot()
        self.assertIsNone(data[self.target]["operations"]["unknown"])
        self.assertIsNone(data[self.target]["operations"]["oldestUnresolvedSeconds"])
        self.assertEqual(data[self.target]["operations"]["remaining"], 9999)

    async def check_overlapping_diagnostics(self, mode, *, configure_recovery=False):
        self.wire.account_type = mode
        executor = self.app.state.operation_executor
        for target in self.ids:
            scope = await executor.scope(self.identity, target, reconcile=False)
            self.assertIsNotNone(scope.account)
            self.scans[target] = dict(self.scan, epoch=scope.epoch)
            with self.repo.db(write=True) as db:
                for state in ("submitting", "awaiting_confirmation", "unknown", "unknown"):
                    db.execute(
                        """INSERT INTO central_operations
                           (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,
                            state,created_at,updated_at,account_scope,origin_epoch)
                           VALUES (?,?,?,?,?,?,'fixture',?,?,?,?,?)""",
                        (
                            target,
                            self.identity.workspace_id,
                            self.identity.user_id,
                            str(uuid4()),
                            T,
                            "interaction" if state == "awaiting_confirmation" else "message",
                            state,
                            time(),
                            time(),
                            scope.account,
                            scope.epoch,
                        ),
                    )

        def counts(view, target, *, visible=True):
            stats = view[target]["operations"]
            self.assertEqual((stats["used"], stats["remaining"]), (4, 9996))
            self.assertEqual(
                (stats["submitting"], stats["awaitingConfirmation"], stats["unknown"]),
                (1, 1, 2) if visible else (None, None, None),
            )
            self.assertEqual(stats["oldestUnresolvedSeconds"] is not None, visible)

        # The first device has checked alpha but is still waiting for beta.
        first = asyncio.Event()
        release = asyncio.Event()
        original = executor.scope

        async def overlap(owner, target, *, reconcile):
            self.assertFalse(reconcile)
            if owner.device_id == self.identity.device_id and target == self.ids[1]:
                await release.wait()
            result = await original(owner, target, reconcile=False)
            if owner.device_id == self.identity.device_id and target == self.target:
                first.set()
            return result

        token = "synthetic-diagnostics-peer"
        self.repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={login_cookie(self.app): token},
        ) as peer:
            with patch.object(executor, "scope", side_effect=overlap):
                slow = asyncio.create_task(self.snapshot())
                try:
                    await asyncio.wait_for(first.wait(), 1)
                    self.wire.account_type = "unknown"
                    if configure_recovery:
                        response = await peer.post(
                            self.base + "/recovery",
                            json={"policy": "enabled", "expectedRevision": 0, "connectionEpoch": self.epoch},
                        )
                        self.assertEqual(response.status_code, 409, response.text)
                        self.assertIn("无法核验 Codex 账号", response.json()["detail"])
                    else:
                        current = await peer.get(self.path)
                        self.assertEqual(current.status_code, 200)
                        self.assertEqual(current.json()["inFlightReads"], 1)
                        view = {t["targetId"]: t for t in current.json()["targets"]}
                        counts(view, self.target, visible=False)
                        counts(view, self.ids[1])
                finally:
                    release.set()
                    late = await slow
        counts(late, self.target, visible=False)
        counts(late, self.ids[1])
        self.wire.account_type = mode
        counts(await self.snapshot(), self.target)
        self.assertFalse(self.calls("turn/start"))
        self.assertFalse(self.calls("thread/resume"))
        self.assertFalse((await self.b.get(self.path)).json()["targets"])

    async def test_late_diagnostics_after_unknown_signed_in_identity(self):
        await self.check_overlapping_diagnostics("chatgpt")

    async def test_late_diagnostics_after_unknown_signed_out_identity(self):
        await self.check_overlapping_diagnostics(None)

    async def test_late_diagnostics_after_unknown_api_key_identity(self):
        await self.check_overlapping_diagnostics("apiKey")

    async def test_late_diagnostics_after_recovery_cannot_verify_identity(self):
        await self.check_overlapping_diagnostics("chatgpt", configure_recovery=True)

    async def test_account_validation_is_bounded_and_never_recovers_or_dispatches(self):
        counts = [len(self.calls(method)) for method in ("thread/resume", "turn/start")]
        self.wire.fail_create = True
        await self.a.post(self.base + "/threads", json=self.body(cwd=self.wire.cwd))

        async def stalled(*, fresh=False, allow_accountless=False):
            self.assertTrue(fresh)
            self.assertTrue(allow_accountless)
            await asyncio.Event().wait()

        recovery = self.app.state.operation_journal.recovery
        with (
            patch.object(self.entry.usage, "account_identity", side_effect=stalled) as identity,
            patch.object(self.runtime.active[self.ids[1]].usage, "account_identity", AsyncMock()) as healthy,
            patch.object(recovery, "reconcile", AsyncMock()) as reconcile,
        ):
            snapshot = await asyncio.wait_for(self.snapshot(), 0.95)
            self.assertIsNone(snapshot[self.target]["operations"]["unknown"])
            self.assertEqual(snapshot[self.target]["scan"], self.scan)
            self.assertEqual(identity.await_count, 1)
            healthy.assert_not_called()
            reconcile.assert_not_called()
            self.assertEqual(counts, [len(self.calls(method)) for method in ("thread/resume", "turn/start")])
            self.assertEqual(len(self.calls("thread/start")), 1)
