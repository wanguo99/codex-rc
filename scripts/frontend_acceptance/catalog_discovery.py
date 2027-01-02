"""W08-124 through W08-129 on temporary SQLite, in-process ASGI and two FakeWires.

Run with PYTHONPATH=backend:tests .venv/bin/python -B scripts/frontend_acceptance/catalog_discovery.py.
"""

import asyncio
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from codex_rc.server.runtime import SCAN_INTERVAL
from test_commercial_runtime_events import RuntimeEvents, Workspace, until
from test_sessions import OTHER, T, metadata


class CatalogDiscovery(RuntimeEvents):
    def count(self, name, method):
        return sum(m == method for m, _ in self.wires[name].calls)

    async def active(self):
        response = await self.a.get(self.root + "/active-threads")
        self.assertEqual(response.status_code, 200)
        return response.json()

    async def test_W08_124_same_workspace_shares_scans(self):
        unrelated = Workspace(self, self.b)
        self.assertFalse((await unrelated.event())["targets"])
        self.assertIsNone(self.alpha.scan_task)
        self.assertIsNone(self.beta.scan_task)
        first = await self.subscribe(self.a)
        await self.attached()
        workers = [self.alpha.scan_task, self.beta.scan_task]
        self.assertTrue(all(workers))
        peer = Workspace(self, self.peer())
        catalog = (await peer.event())["targets"]
        self.assertEqual(set(catalog), set(self.ids))
        self.assertEqual(workers, [self.alpha.scan_task, self.beta.scan_task])
        for entry, name in ((self.alpha, "alpha"), (self.beta, "beta")):
            self.assertEqual(catalog[entry.target]["epoch"], entry.manager.epoch)
            self.assertEqual(self.count(name, "thread/loaded/list"), 1)
            self.assertEqual(self.count(name, "thread/resume"), 1)
        await first.close()
        self.assertEqual(workers, [self.alpha.scan_task, self.beta.scan_task])

    async def test_W08_125_wakeup_replaces_verified_projection(self):
        # The native loaded set also contains an item outside the current-account listing.
        self.wire.created[OTHER] = metadata(OTHER)
        self.wire.unloaded.add(T)
        stream = await self.subscribe(self.a)
        manager = self.alpha.manager
        await until(lambda: not manager.scan_health.stale)
        self.assertEqual(SCAN_INTERVAL, 5)
        self.assertEqual((await self.active())["loadedIds"], [])
        self.assertEqual(self.count("alpha", "thread/resume"), 0)
        before = manager.catalog_revision
        self.wire.unloaded.remove(T)
        await self.wire.q.put(json.dumps({"method": "thread/started", "params": {"thread": {"id": T}}}))
        await self.attached()
        await stream.event(
            accept=lambda event: event["targets"][self.alpha.target]["catalogRevision"] > before
        )
        self.assertEqual((await self.active())["loadedIds"], [T])
        self.assertEqual(self.count("alpha", "thread/resume"), 1)
        self.assertFalse(
            any(
                p.get("threadId") == OTHER
                for m, p in self.wire.calls
                if m in ("thread/read", "thread/resume")
            )
        )
        self.assertTrue(
            all(
                p["currentAccountOnly"] and not p["archived"]
                for m, p in self.wire.calls
                if m == "thread/list"
            )
        )
        self.wire.unloaded.add(T)
        await self.wire.q.put(json.dumps({"method": "thread/closed", "params": {"threadId": T}}))
        await until(lambda: T not in manager.verified)
        self.assertEqual((await self.active())["loadedIds"], [])
        self.assertEqual(self.count("alpha", "thread/resume"), 1)

    async def test_W08_126_backoff_quarantines_the_old_projection(self):
        stream = await self.subscribe(self.a)
        await self.attached()
        manager = self.alpha.manager
        before = manager.catalog_revision
        epoch = manager.epoch
        health = manager.scan_health
        previous = health.last_success
        elapsed = 0
        started = int(time.time())
        sleeps = []

        async def advance(delay):
            nonlocal elapsed
            if asyncio.current_task() is not self.alpha.scan_task:
                return await asyncio.sleep(delay)
            sleeps.append((delay, health.retry_at - started, health.failures))
            elapsed += delay
            manager.scan_wakeup.set()
            await asyncio.sleep(0)

        clock = SimpleNamespace(**vars(asyncio))
        clock.sleep = advance
        self.wire.fail_catalog = True
        with (
            patch("codex_rc.server.runtime.asyncio", clock),
            patch("codex_rc.server.runtime.time", lambda: started + elapsed),
            patch("codex_rc.server.runtime.monotonic", lambda: 100 + elapsed),
            patch("codex_rc.session_scan.monotonic", lambda: 100 + elapsed),
        ):
            manager.scan_wakeup.set()
            await until(lambda: health.degraded and self.alpha.scan_task is None)
        self.assertEqual(sleeps, [(1, 1, 1), (2, 3, 2), (5, 8, 3), (10, 18, 4), (20, 38, 5)])
        diag = self.runtime.scan_diagnostics(self.identity, self.alpha.target)
        self.assertEqual(diag["epoch"], epoch)
        self.assertEqual(diag["consecutiveFailures"], 6)
        self.assertTrue(diag["stale"] and diag["degraded"])
        self.assertEqual(diag["lastSuccessAt"], previous)
        self.assertIsNone(diag["nextRetryAt"])
        await stream.event(
            accept=lambda event: event["targets"][self.alpha.target]["catalogRevision"] > before
        )
        active = await self.active()
        self.assertFalse(active["loadedComplete"])
        self.assertEqual(active["loadedIds"], [])
        self.assertFalse(self.beta.manager.scan_health.stale)
        self.wire.fail_catalog = False
        self.assertEqual((await self.a.post(self.root + "/scan")).status_code, 200)
        await until(lambda: self.alpha.scan_task is not None)
        self.assertFalse(health.degraded or health.stale)
        self.assertEqual((await self.active())["loadedIds"], [T])

    async def test_W08_127_manual_scan_waits_and_rechecks_access(self):
        # The existing lock race invalidates the waiting device and observes a 403.
        await self.test_scan_lock_serializes_manual_refresh_and_rechecks_revocation_before_attach()
        self.assertEqual(self.count("alpha", "thread/resume"), 0)
        # A different, still authorized device can now acquire that same lock once.
        self.assertFalse(self.alpha.manager.scan_lock.locked())
        self.assertEqual((await self.a.post(self.root + "/scan")).status_code, 200)
        self.assertEqual(self.count("alpha", "thread/resume"), 1)
        self.assertEqual((await self.active())["loadedIds"], [T])

    async def test_W08_128_only_last_workbench_releases_scans(self):
        first = await self.subscribe(self.a)
        second = await self.subscribe(self.peer())
        await self.attached()
        workers = [self.alpha.scan_task, self.beta.scan_task]
        await first.close()
        self.assertEqual(workers, [self.alpha.scan_task, self.beta.scan_task])
        await second.close()
        await until(lambda: self.alpha.scan_task is None and self.beta.scan_task is None)
        self.assertTrue(all(task.done() for task in workers))
        for entry, name in ((self.alpha, "alpha"), (self.beta, "beta")):
            self.assertFalse(entry.manager.watchers)
            self.assertTrue(entry.online and not entry.rpc.closed.is_set())
            self.assertFalse(
                any(
                    m.startswith("turn/") or m in {"thread/archive", "thread/delete", "thread/close"}
                    for m, _ in self.wires[name].calls
                )
            )

    async def test_W08_129_new_workbench_rechecks_loaded_ids(self):
        # Expire both hints, unload beta and reconnect with alpha's attach paused.
        await self.test_returning_workbench_revalidates_only_still_loaded_threads()
        for name in ("alpha", "beta"):
            self.assertGreaterEqual(self.count(name, "thread/loaded/list"), 2)
        self.assertFalse(self.beta.manager.verified)
        self.assertEqual((await self.active())["loadedIds"], [T])
        removed = await self.a.get(f"/api/v2/targets/{self.beta.target}/active-threads")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.json()["loadedIds"], [])
        self.assertTrue(removed.json()["loadedComplete"])
        self.assertEqual(self.count("beta", "thread/resume"), 1)


if __name__ == "__main__":
    suite = unittest.TestSuite(
        CatalogDiscovery(name) for name in sorted(vars(CatalogDiscovery)) if name.startswith("test_W08_")
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful() or result.testsRun != 6)
