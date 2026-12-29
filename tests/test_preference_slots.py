"""Short, bounded preference bursts against isolated synthetic owners."""

import asyncio
from contextlib import AsyncExitStack
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from catalog_fixture import CatalogFixture
from codex_rc.server.preferences import PreferenceSlots
from test_sessions import T


async def queued(slots, expected):
    async with asyncio.timeout(2):
        while len(slots.waiting) != expected:
            await asyncio.sleep(0)


class SlotTests(unittest.IsolatedAsyncioTestCase):
    async def test_global_limit_fifo_and_cancellation_at_handoff(self):
        slots = PreferenceSlots()
        slots.WAIT_SECONDS = 5
        order = []

        async def request(user, target):
            async with slots.acquire(user, target, readonly=True):
                self.assertLessEqual(slots.active.total(), 16)
                self.assertLessEqual(slots.active[target], 2)
                order.append(user)

        async with AsyncExitStack() as stack:
            for i in range(15):
                await stack.enter_async_context(slots.acquire("a", str(i // 2), readonly=True))
            async with slots.acquire("a", "7", readonly=True):
                slow = asyncio.create_task(request("a", "0"))
                await queued(slots, 1)
                cancelled = asyncio.create_task(request("b", "8"))
                await queued(slots, 2)
                first = asyncio.create_task(request("c", "9"))
                await queued(slots, 3)
                second = asyncio.create_task(request("d", "10"))
                await queued(slots, 4)
                self.assertFalse(order)
                # Release only one unrelated target, then cancel immediately after grant.
            self.assertEqual(slots.active["8"], 1)
            cancelled.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await cancelled
            await asyncio.gather(first, second)
            self.assertEqual(order, ["c", "d"])
            self.assertEqual(slots.active.total(), 15)
            self.assertFalse(slow.done())
            slow.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await slow
        self.assertFalse(slots.waiting)
        self.assertFalse(slots.active)

    async def test_queue_bounds_allow_another_user(self):
        slots = PreferenceSlots()
        slots.WAIT_SECONDS = 5

        async def request(user, target):
            async with slots.acquire(user, target, readonly=True):
                pass

        async with AsyncExitStack() as stack:
            for i in range(16):
                await stack.enter_async_context(slots.acquire("one", str(i), readonly=True))
            waiters = [asyncio.create_task(request("one", str(i))) for i in range(8)]
            await queued(slots, 8)
            with self.assertRaises(HTTPException) as exc:
                await request("one", "different")
            self.assertEqual(exc.exception.status_code, 429)
            waiters.append(asyncio.create_task(request("two", "another")))
            await queued(slots, 9)
            self.assertFalse(any(t.done() for t in waiters))
        await asyncio.gather(*waiters)
        self.assertFalse(slots.active)
        self.assertFalse(slots.waiting)


class PreferenceBurstTests(CatalogFixture):
    async def asyncSetUp(self):
        self.slots = PreferenceSlots()
        self.slots.WAIT_SECONDS = 5
        with patch("codex_rc.server.preferences.PreferenceSlots", return_value=self.slots):
            await super().asyncSetUp()
        self.target = self.ids[0]
        self.path = f"/api/v2/targets/{self.target}/preferences"
        view = (await self.a.get(self.path)).json()
        self.reading = (
            f"/api/v2/targets/{self.target}/threads/{T}/reading?epoch={view['epoch']}&scope={view['scope']}"
        )
        self.body = dict(connectionEpoch=view["epoch"], scope=view["scope"], revision=0, data={"pins": [T]})

    def hold(self):
        return self.slots.acquire(self.identity.user_id, self.target, readonly=True)

    async def test_startup_read_precedes_workspace_subscription(self):
        entry = self.runtime.active.pop(self.target)
        entry.automatic = True
        task = asyncio.create_task(self.a.get(self.path))
        try:
            async with asyncio.timeout(1):
                while not self.runtime.startup_reads:
                    await asyncio.sleep(0.005)
            self.assertNotIn(self.target, self.runtime.active)
            # Publish the fixture's already verified connection without starting a second task.
            with patch("asyncio.create_task", side_effect=lambda coro: (coro.close(), entry.task)[1]):
                self.runtime._publish_connection(entry)
            self.assertEqual((await task).status_code, 200)
            self.assertFalse(self.runtime.startup_reads)
        finally:
            self.runtime.active[self.target] = entry
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_only_preference_get_waits_for_existing_auto_restore(self):
        entry = self.runtime.active[self.target]
        entry.automatic = True
        entry.online = False
        entry.verification_done.clear()
        pending = asyncio.create_task(self.a.get(self.path))
        try:
            await asyncio.sleep(0.05)
            self.assertFalse(pending.done())
            self.assertEqual((await self.a.patch(self.path, json=self.body)).status_code, 409)
            self.assertEqual((await self.b.get(self.path)).status_code, 404)
            self.assertEqual((await self.a.get(self.reading)).status_code, 409)
        finally:
            entry.online = True
            entry.verification_done.set()
            result = await pending
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["revision"], 0)

    async def test_mixed_burst_preserves_cas_and_limit(self):
        async with self.hold(), self.hold():
            calls = [
                self.a.get(self.path),
                self.a.get(self.reading),
                self.a.patch(self.path, json=self.body),
                self.a.patch(self.path, json=self.body),
            ]
            tasks = [asyncio.create_task(c) for c in calls]
            await queued(self.slots, 4)
            self.assertEqual((await self.b.get(self.path)).status_code, 404)
            other = await self.a.get(f"/api/v2/targets/{self.ids[1]}/preferences")
            self.assertEqual(other.status_code, 200)
            busy = await self.a.get(self.path)
            self.assertEqual(busy.status_code, 429)
            self.assertEqual(busy.headers.get("retry-after"), "1")
            denied = await self.a.patch(self.path, json=self.body)
            self.assertEqual(denied.status_code, 429)
            self.assertNotIn("retry-after", denied.headers)
        results = await asyncio.gather(*tasks)
        self.assertEqual(sorted(r.status_code for r in results), [200, 200, 200, 409])
        self.assertEqual((await self.a.get(self.path)).json()["revision"], 1)
        self.assertFalse(self.slots.active)
        self.assertFalse(self.slots.waiting)

    async def test_slow_read_logs_only_timings_and_limits_repeats(self):
        module = "codex_rc.server.preferences"
        with (
            patch(module + ".monotonic", side_effect=[1, 1.25, 3.5, 3.5, 4, 4, 8, 8]),
            self.assertLogs(module, level="WARNING") as logs,
        ):
            for _ in range(2):
                self.assertEqual((await self.a.get(self.path)).status_code, 200)
        self.assertEqual(
            [record.getMessage() for record in logs.records],
            ["Slow preference GET queue_ms=250 account_ms=2250 total_ms=2500"],
        )

    async def test_timeout_and_stale_connection(self):
        manager = self.runtime.active[self.target].manager
        old = manager.epoch
        try:
            async with self.hold(), self.hold():
                self.slots.WAIT_SECONDS = 0.01
                busy = await self.a.get(self.reading)
                self.assertEqual(busy.status_code, 429)
                self.assertEqual(busy.headers.get("retry-after"), "1")
                self.assertFalse(self.slots.waiting)
                self.slots.WAIT_SECONDS = 5
                delayed = asyncio.create_task(self.a.get(self.path))
                await queued(self.slots, 1)
                manager.epoch = "changed"
            result = await delayed
            self.assertEqual(result.status_code, 409)
            self.assertEqual(result.json()["code"], "STALE_SCOPE")
            self.assertFalse(self.slots.active)
        finally:
            manager.epoch = old

    async def test_queued_write_rechecks_revoked_device_before_native_read(self):
        usage = self.runtime.active[self.target].usage
        with patch.object(usage, "account_scope") as probe:
            async with self.hold(), self.hold():
                delayed = asyncio.create_task(self.a.patch(self.path, json=self.body))
                await queued(self.slots, 1)
                with self.app.state.repository.db(write=True) as db:
                    db.execute("UPDATE devices SET revoked_at=1 WHERE id=?", (self.identity.device_id,))
            result = await delayed
            self.assertEqual(result.status_code, 403)
            probe.assert_not_awaited()
        self.assertFalse(self.slots.active)
        self.assertFalse(self.slots.waiting)
