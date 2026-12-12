"""Owner diagnostics use synthetic scan data and disclose no journal objects."""

import asyncio
from unittest.mock import AsyncMock, patch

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

        def scan(owner, target):
            self.assertEqual(owner.user_id, self.identity.user_id)
            return self.scan if target == self.target else None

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

    async def test_account_validation_is_bounded_and_never_recovers_or_dispatches(self):
        counts = [len(self.calls(method)) for method in ("thread/resume", "turn/start")]
        self.wire.fail_create = True
        await self.a.post(self.base + "/threads", json=self.body(cwd=self.wire.cwd))

        async def stalled(*, fresh=False):
            self.assertTrue(fresh)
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
