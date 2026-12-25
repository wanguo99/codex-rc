"""Isolated Codex RC reads under contention, browser disconnects and authorization loss."""

import asyncio
import json
from time import time
from unittest.mock import patch

import httpx
from browser_client import COOKIE, AsyncBrowserClient

from central_catalog_fixture import CatalogFixture
from test_sessions import T


class ReadPressureTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.target, self.peer = self.ids
        self.base = f"/api/v2/targets/{self.target}"
        self.wire = self.wires["alpha"]
        self.entry = self.runtime.active[self.target]
        await self.entry.manager.scan()
        self.wire.calls.clear()
        self.budget = self.app.state.read_budget
        self.snapshots = self.app.state.snapshot_budget

    async def wait_readers(self, count):
        async with asyncio.timeout(2):
            while self.budget.targets.get(self.target, 0) != count or not self.wire.calls:
                await asyncio.sleep(0.005)

    async def test_slow_catalog_cannot_starve_snapshots_or_other_devices(self):
        self.wire.pause_catalog = asyncio.Event()
        readers = [asyncio.create_task(self.a.get(self.base + "/threads")) for _ in range(4)]
        try:
            await self.wait_readers(4)
            before = self.wire.calls.copy()
            activity = await self.a.get(self.base + "/pending")
            self.assertEqual(activity.status_code, 200)
            self.assertTrue(activity.json()["complete"])
            active = await self.a.get(self.base + "/active-threads")
            self.assertEqual(active.json()["loadedIds"], [T])
            self.assertEqual(self.wire.calls, before)
            self.assertFalse(self.snapshots.targets)
            self.assertEqual((await self.b.get(self.base + "/pending")).status_code, 404)
            self.assertEqual((await self.a.get(f"/api/v2/targets/{self.peer}/threads")).status_code, 200)
            busy = await self.a.get(self.base + "/threads")
            self.assertEqual(busy.status_code, 429)
            self.assertEqual(busy.headers["retry-after"], "1")
            self.assertEqual(self.budget.targets[self.target], 4)
        finally:
            self.wire.pause_catalog.set()
            await asyncio.gather(*readers)
        self.assertFalse(self.budget.targets)
        self.assertFalse(self.budget.owners)

    async def test_snapshot_admission_is_bounded_scoped_and_logs_no_identifiers(self):
        for _ in range(4):
            self.snapshots.acquire(self.identity.user_id, self.target)
        try:
            with self.assertLogs("codex_rc.central.budget", "WARNING") as messages:
                first = await self.a.get(self.base + "/pending")
                second = await self.a.get(self.base + "/pending")
                self.assertEqual([first.status_code, second.status_code], [429, 429])
                self.assertEqual((await self.b.get(self.base + "/pending")).status_code, 404)
                self.assertEqual((await self.a.get(self.base + "/threads")).status_code, 200)
                self.assertEqual((await self.a.get(f"/api/v2/targets/{self.peer}/pending")).status_code, 200)
            self.assertEqual(len(messages.output), 1)
            record = messages.output[0]
            self.assertIn("view=pending_index status=429 limit=target", record)
            self.assertIn(first.json()["requestId"], record)
            for value in (self.identity.user_id, self.target, self.base, self.wire.name):
                self.assertNotIn(value, record)
            self.assertEqual((await self.a.get("/api/v2/diagnostics")).json()["inFlightReads"], 4)
        finally:
            for _ in range(4):
                self.snapshots.release(self.identity.user_id, self.target)
        self.assertEqual((await self.a.get(self.base + "/pending")).status_code, 200)
        self.assertFalse(self.snapshots.owners)

    async def test_web_rate_limit_stays_distinct_from_brief_read_contention(self):
        auth = self.app.state.auth
        for _ in range(600 - len(auth.requests.get(self.identity.device_id, ()))):
            auth.limit(self.identity)
        with self.assertLogs("codex_rc.central.budget", "WARNING") as messages:
            response = await self.a.get(self.base + "/pending")
        self.assertEqual(response.status_code, 429)
        self.assertNotIn("retry-after", response.headers)
        self.assertIn("limit=request_rate", messages.output[0])
        self.assertFalse(self.snapshots.targets)
        self.assertFalse(self.budget.targets)

    async def test_transient_identity_failure_does_not_retire_an_interaction_or_mask_revocation(self):
        await self.wire.q.put(
            json.dumps(
                {
                    "id": 42,
                    "method": "item/commandExecution/requestApproval",
                    "params": {
                        "threadId": T,
                        "command": "printf fixture",
                        "cwd": "/fixture",
                        "availableDecisions": ["accept", "decline"],
                    },
                }
            )
        )
        state = self.entry.manager.states[T]
        async with asyncio.timeout(2):
            while not state.pending:
                await asyncio.sleep(0.005)
        path = f"{self.base}/threads/{T}/interactions"
        initial = (await self.a.get(path)).json()["pending"]
        self.assertEqual(len(initial), 1)
        with patch.object(self.entry.usage, "account_identity", side_effect=TimeoutError):
            with self.assertLogs("codex_rc.central.budget", "WARNING") as messages:
                unavailable = await self.a.get(path)
            self.assertEqual(unavailable.status_code, 503)
            self.assertEqual(unavailable.json()["code"], "TARGET_READ_UNAVAILABLE")
            self.assertNotIn("pending", unavailable.json())
            self.assertIn("view=interactions status=503", messages.output[0])
        self.assertEqual((await self.a.get(path)).json()["pending"], initial)

        async def revoke_while_waiting(*, fresh):
            self.assertTrue(fresh)
            with self.runtime.registry.repo.db() as db:
                approval = db.execute(
                    "SELECT id FROM approved_bindings WHERE target_id=?", (self.target,)
                ).fetchone()[0]
            self.runtime.registry.revoke(approval)
            raise TimeoutError()

        with patch.object(self.entry.usage, "account_identity", side_effect=revoke_while_waiting):
            denied = await self.a.get(path)
        self.assertEqual(denied.status_code, 404)
        self.assertNotIn("pending", denied.json())
        self.assertFalse(self.budget.targets)
        self.assertFalse(self.wire.responses)

    def browser(self, closed):
        # The browser stops receiving without cancelling the ASGI server task.
        async def connection(scope, receive, send):
            async def receive_with_disconnect():
                await closed.wait()
                return {"type": "http.disconnect"}

            await self.app(scope, receive_with_disconnect, send)

        connection.state = self.app.state
        return AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=connection),
            headers={"origin": self.origin},
            cookies=self.a.cookies,
        )

    async def test_switch_session_frees_transcript_waiter_and_does_not_interrupt_codex(self):
        closed = asyncio.Event()
        self.wire.pause = asyncio.Event()
        path = self.base + f"/threads/{T}/transcript"
        async with self.browser(closed) as browser:
            reading = asyncio.create_task(browser.get(path))
            try:
                await self.wait_readers(1)
                closed.set()
                await asyncio.wait_for(reading, 2)
                self.assertFalse(self.budget.targets)
                self.assertFalse(self.entry.rpc.waiters)
                self.assertFalse(self.entry.rpc.closed.is_set())
                self.assertNotIn("turn/interrupt", [method for method, _ in self.wire.calls])
            finally:
                self.wire.pause.set()
                closed.set()
                await asyncio.gather(reading, return_exceptions=True)
            self.assertEqual((await self.a.get(path)).status_code, 200)

    async def test_disconnect_of_one_shared_catalog_reader_keeps_the_peer_alive(self):
        closed = asyncio.Event()
        self.wire.pause_catalog = asyncio.Event()
        path = self.base + "/threads"
        async with self.browser(closed) as browser:
            first = asyncio.create_task(browser.get(path))
            other = asyncio.create_task(self.a.get(path))
            try:
                await self.wait_readers(2)
                closed.set()
                await asyncio.wait_for(first, 2)
                self.assertFalse(other.done())
                self.assertEqual(self.budget.targets[self.target], 1)
                self.assertEqual(sum(m == "thread/list" for m, _ in self.wire.calls), 1)
            finally:
                self.wire.pause_catalog.set()
                closed.set()
                await asyncio.gather(first, other, return_exceptions=True)
            self.assertEqual(other.result().status_code, 200)
            self.assertFalse(self.budget.targets)

    async def test_two_devices_cancel_and_retry_one_throttled_shared_read(self):
        # A8: independent logins for one owner share a catalog, not cancellation.
        token = "fixture-second-catalog-device"
        auth = self.app.state.auth
        self.app.state.repository.issue(self.identity.user_id, "hash", auth.digest(token), time() + 600)
        self.assertNotEqual(auth.identity(token).device_id, self.identity.device_id)
        closed = asyncio.Event()
        self.wire.pause_catalog = asyncio.Event()
        path = self.base + "/threads"
        async with (
            self.browser(closed) as phone,
            AsyncBrowserClient(
                base_url=self.origin,
                transport=httpx.ASGITransport(app=self.app),
                headers={"origin": self.origin},
                cookies={COOKIE: token},
            ) as desktop,
        ):
            first = asyncio.create_task(phone.get(path))
            others = [asyncio.create_task(desktop.get(path)) for _ in range(self.budget.target_limit - 1)]
            try:
                await self.wait_readers(self.budget.target_limit)
                with self.assertLogs("codex_rc.central.budget", "WARNING") as logs:
                    busy = await desktop.get(path)
                self.assertEqual(busy.status_code, 429)
                self.assertEqual(busy.headers["retry-after"], "1")
                self.assertEqual(len(logs.output), 1)
                self.assertIn("view=threads status=429 limit=target", logs.output[0])
                closed.set()
                await asyncio.wait_for(first, 2)
                self.assertEqual(self.budget.targets[self.target], len(others))
                self.assertTrue(all(not reader.done() for reader in others))
                self.assertEqual((await self.b.get(path)).status_code, 404)
                await asyncio.sleep(int(busy.headers["retry-after"]))
                others.append(asyncio.create_task(desktop.get(path)))
                await self.wait_readers(self.budget.target_limit)
                self.assertEqual(sum(m == "thread/list" for m, _ in self.wire.calls), 1)
            finally:
                closed.set()
                self.wire.pause_catalog.set()
                await asyncio.gather(first, *others, return_exceptions=True)
            for reader in others:
                self.assertEqual(reader.result().status_code, 200)
                self.assertEqual(reader.result().json()["targetId"], self.target)
            self.assertEqual(sum(m == "thread/list" for m, _ in self.wire.calls), 1)
            self.assertFalse(self.budget.targets)
            self.assertFalse(self.budget.owners)
            self.assertFalse(self.wire.responses)
