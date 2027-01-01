"""Run only the selected synthetic service fixtures. Save assertion locations, never arguments."""

import asyncio
import json
import sys
import unittest
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch

NAMES = (
    "test_preference_slots",
    "test_management.UsageTests.test_preference_account_does_not_wait_for_quota_and_coalesces_reads",
    "test_management.UsageTests.test_fresh_identity_is_bounded_independent_and_old_probes_do_not_overwrite_new",
    "test_self_enrollment.EnrollmentTests.test_same_ssh_owners_keep_independent_pins_during_shared_activity",
    "test_catalog_controls.CatalogControlTests.test_preferences_cas_target_account_and_revocation",
)


def extra(suite):
    from fastapi import HTTPException
    from test_preference_slots import PreferenceBurstTests, queued

    class Boundaries(PreferenceBurstTests):
        async def test_global_waiters(self):
            slots = self.slots

            async def reader(index):
                async with slots.acquire(str(index // 8), str(index), readonly=True) as waited:
                    self.assertTrue(waited)

            async with asyncio.TaskGroup() as tasks, AsyncExitStack() as stack:
                for index in range(16):
                    await stack.enter_async_context(slots.acquire("active", str(index), readonly=True))
                for index in range(32):
                    tasks.create_task(reader(index))
                await queued(slots, 32)
                # A new user and target cannot be blocked by a per-owner or per-target cap.
                with self.assertRaises(HTTPException) as rejected:
                    async with asyncio.timeout(1), slots.acquire("extra", "extra", readonly=True):
                        self.fail("33rd request admitted")
                self.assertEqual(rejected.exception.status_code, 429)
                self.assertEqual(len(slots.waiting), 32)
            self.assertFalse(slots.active)
            self.assertFalse(slots.waiting)

        async def timings(self, clock):
            module = "codex_rc.server.preferences"
            with (
                patch(module + ".monotonic", side_effect=clock),
                self.assertLogs(module, level="WARNING") as logs,
            ):
                for _ in range(len(clock) // 4):
                    self.assertEqual((await self.a.get(self.path)).status_code, 200)
            return [record.getMessage() for record in logs.records]

        async def test_before_thresholds(self):
            # 1.999s, 2s, then a second slow read 29.999s after the first warning.
            messages = await self.timings([1, 1, 2.999, 2.999, 3, 3.25, 5, 5, 32, 32, 34.999, 34.999])
            self.assertEqual(messages, ["Slow preference GET queue_ms=250 account_ms=1750 total_ms=2000"])

        async def test_at_thresholds(self):
            messages = await self.timings([3, 3.25, 5, 5, 33, 33.125, 35, 35])
            self.assertEqual(
                messages,
                [
                    "Slow preference GET queue_ms=250 account_ms=1750 total_ms=2000",
                    "Slow preference GET queue_ms=125 account_ms=1875 total_ms=2000",
                ],
            )

    for name in ("test_global_waiters", "test_before_thresholds", "test_at_thresholds"):
        suite.addTest(Boundaries(name))


def run():
    root = Path.cwd()
    sys.path[:0] = [str(root / "backend"), str(root / "tests")]
    if sys.argv[1:] == ["--deadlines"]:
        return deadlines()
    if sys.argv[1:]:
        raise SystemExit("Expected --deadlines or no arguments")
    paths = {
        str(root / "tests" / (name.split(".")[0] + ".py")): "tests/" + name.split(".")[0] + ".py"
        for name in NAMES
    }
    paths[__file__] = "scripts/frontend_acceptance/" + Path(__file__).name
    hits = Counter()

    def collect(frame, event, _arg):
        if event == "call" and frame.f_code.co_name.startswith("assert"):
            caller = frame.f_back
            if caller and caller.f_code.co_filename in paths:
                hits[f"{paths[caller.f_code.co_filename]}:{caller.f_lineno}"] += 1

    suite = unittest.defaultTestLoader.loadTestsFromNames(NAMES)
    extra(suite)
    sys.setprofile(collect)
    try:
        # No system SSH trust material is part of these synthetic remote-owner fixtures.
        with patch("codex_rc.server.services.load_system_loopback_key", return_value=None):
            result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        sys.setprofile(None)
    if not result.wasSuccessful() or result.testsRun != 15 or result.skipped or result.expectedFailures:
        raise SystemExit("Incomplete service fixtures")
    print(json.dumps(dict(hits)))


def deadlines():
    """Extra real-clock check independent from tests using a shortened or extended timeout."""
    from test_preference_slots import PreferenceBurstTests

    elapsed = {}

    class ReadDeadlines(PreferenceBurstTests):
        async def verify(self, seconds, status):
            loop = asyncio.get_running_loop()
            with patch.object(asyncio, "timeout", wraps=asyncio.timeout) as observed:
                start = loop.time()
                response = await self.a.get(self.path)
                actual = loop.time() - start
                observed.assert_any_call(seconds)
            self.assertEqual(response.status_code, status)
            self.assertGreaterEqual(actual, seconds)
            self.assertFalse(self.slots.waiting)
            self.assertFalse(self.runtime.startup_reads)
            elapsed[status] = round(actual * 1000)
            return response

        async def test_cutoffs(self):
            # Restore the class default hidden by the parent fixture's 5s override.
            del self.slots.WAIT_SECONDS
            async with self.hold(), self.hold():
                busy = await self.verify(0.75, 429)
                self.assertEqual(busy.headers.get("retry-after"), "1")
            self.assertFalse(self.slots.active)
            entry = self.runtime.active[self.target]
            entry.automatic = True
            entry.online = False
            entry.verification_done.clear()
            try:
                await self.verify(1.5, 409)
                self.assertIs(self.runtime.active[self.target], entry)
                self.assertFalse(entry.online)
                self.assertFalse(self.slots.active)
            finally:
                entry.online = True
                entry.verification_done.set()

    result = unittest.TextTestRunner(verbosity=2).run(ReadDeadlines("test_cutoffs"))
    if not result.wasSuccessful() or set(elapsed) != {429, 409}:
        raise SystemExit("Deadline check incomplete")
    print(json.dumps({"elapsedMsByStatus": elapsed}))


if __name__ == "__main__":
    run()
