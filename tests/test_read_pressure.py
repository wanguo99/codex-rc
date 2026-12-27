"""Isolated Codex RC reads under contention, browser disconnects and authorization loss."""

import asyncio
import json
from time import time
from unittest.mock import patch

import httpx
from browser_client import COOKIE, AsyncBrowserClient

from catalog_fixture import CatalogFixture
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

    async def wait_readers(self, count, method):
        # Budget admission and unrelated account probes can precede the paused RPC.
        async with asyncio.timeout(2):
            while self.budget.targets.get(self.target, 0) != count or not any(
                name == method for name, _ in self.wire.calls
            ):
                await asyncio.sleep(0.005)

    async def test_restart_burst_uses_released_slots_without_rejecting_reads(self):
        for _ in range(4):
            self.budget.acquire(self.identity.user_id, self.target)
        paths = ["/threads", "/limits", f"/threads/{T}/control", f"/threads/{T}/message-time"]
        tasks = [asyncio.create_task(self.a.get(self.base + path)) for path in paths]
        try:
            async with asyncio.timeout(1):
                while len(self.budget.waiting) != 4:
                    await asyncio.sleep(0.005)
            self.assertEqual(self.budget.targets[self.target], 4)
            self.assertEqual((await self.b.get(self.base + "/threads")).status_code, 404)
            self.assertEqual((await self.a.get(self.base + "/threads")).status_code, 429)
        finally:
            for _ in range(4):
                self.budget.release(self.identity.user_id, self.target)
            responses = await asyncio.gather(*tasks)
        self.assertEqual([r.status_code for r in responses], [200] * 4)
        self.assertFalse(self.budget.waiting or self.budget.targets or self.budget.owners)

    async def test_cancel_at_slot_handoff_and_reject_replaced_epoch(self):
        user = self.identity.user_id
        for _ in range(4):
            self.budget.acquire(user, self.target)
        task = asyncio.create_task(self.budget.acquire_read(self.runtime, self.identity, self.target))
        await asyncio.sleep(0)
        self.budget.release(user, self.target)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.budget.targets[self.target], 3)
        self.budget.acquire(user, self.target)
        request = asyncio.create_task(self.a.get(self.base + "/threads"))
        async with asyncio.timeout(1):
            while not self.budget.waiting:
                await asyncio.sleep(0.005)
        with patch.object(self.entry.manager, "epoch", "replacement"):
            for _ in range(4):
                self.budget.release(user, self.target)
            self.assertEqual((await request).status_code, 409)
        self.assertFalse(self.budget.waiting or self.budget.targets or self.budget.owners)

    async def test_slow_catalog_cannot_starve_snapshots_or_other_devices(self):
        self.wire.pause_catalog = asyncio.Event()
        readers = [asyncio.create_task(self.a.get(self.base + "/threads")) for _ in range(4)]
        try:
            await self.wait_readers(4, "thread/list")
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
            with self.assertLogs("codex_rc.server.budget", "WARNING") as messages:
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
        with self.assertLogs("codex_rc.server.budget", "WARNING") as messages:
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
            with self.assertLogs("codex_rc.server.budget", "WARNING") as messages:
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

    async def test_switch_session_cancels_a_pending_control_read(self):
        closed, started, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def wait_for_scope(_thread):
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

        path = self.base + f"/threads/{T}/control"
        async with self.browser(closed) as browser:
            with patch.object(self.entry.manager, "read_scope", side_effect=wait_for_scope):
                reading = asyncio.create_task(browser.get(path))
                try:
                    await asyncio.wait_for(started.wait(), 2)
                    self.assertEqual(self.budget.targets[self.target], 1)
                    closed.set()
                    await asyncio.wait_for(reading, 2)
                    self.assertTrue(stopped.is_set())
                    self.assertFalse(self.budget.targets)
                    self.assertFalse(self.budget.owners)
                    self.assertFalse(self.entry.rpc.closed.is_set())
                finally:
                    closed.set()
                    reading.cancel()
                    await asyncio.gather(reading, return_exceptions=True)
        self.assertEqual((await self.a.get(path)).status_code, 200)
        self.assertNotIn("turn/interrupt", [method for method, _ in self.wire.calls])

    async def test_switch_session_frees_transcript_waiter_and_does_not_interrupt_codex(self):
        closed = asyncio.Event()
        self.wire.pause = asyncio.Event()
        path = self.base + f"/threads/{T}/transcript"
        async with self.browser(closed) as browser:
            reading = asyncio.create_task(browser.get(path))
            try:
                await self.wait_readers(1, "thread/items/list")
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
                await self.wait_readers(2, "thread/list")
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
            self.assertEqual(sum(m == "thread/list" for m, _ in self.wire.calls), 1)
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
                await self.wait_readers(self.budget.target_limit, "thread/list")
                with self.assertLogs("codex_rc.server.budget", "WARNING") as logs:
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
                await self.wait_readers(self.budget.target_limit, "thread/list")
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

    async def test_two_devices_share_transcript_until_last_reader_leaves(self):
        token = "fixture-second-transcript-device"
        auth = self.app.state.auth
        self.app.state.repository.issue(self.identity.user_id, "hash", auth.digest(token), time() + 600)
        self.assertNotEqual(auth.identity(token).device_id, self.identity.device_id)
        closed = asyncio.Event()
        self.wire.pause = asyncio.Event()
        path = self.base + f"/threads/{T}/transcript"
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
            try:
                await self.wait_readers(1, "thread/items/list")
                second = asyncio.create_task(desktop.get(path))
                await self.wait_readers(2, "thread/items/list")
                self.assertEqual((await self.b.get(path)).status_code, 404)
                closed.set()
                await asyncio.wait_for(first, 2)
                self.assertFalse(second.done())
                self.assertEqual(self.budget.targets[self.target], 1)
            finally:
                self.wire.pause.set()
                closed.set()
                await asyncio.gather(first, return_exceptions=True)
            self.assertEqual((await second).status_code, 200)
            for method in ("thread/turns/list", "thread/items/list"):
                self.assertEqual(sum(m == method for m, _ in self.wire.calls), 1)
            # Completed pages never become an implicit response cache.
            self.assertEqual((await desktop.get(path)).status_code, 200)
            self.assertEqual(sum(m == "thread/items/list" for m, _ in self.wire.calls), 2)
            self.assertFalse(self.budget.targets)
            self.assertFalse(self.entry.rpc.waiters)

    async def test_transcript_sharing_is_scoped_to_cursor_thread_archive_and_revision(self):
        manager = self.entry.manager
        path = self.base + f"/threads/{T}/transcript"
        hold = asyncio.Event()
        observed = []

        async def delayed(thread_id, cursor, *, archived):
            observed.append((thread_id, cursor, archived))
            await hold.wait()
            return {"turns": [], "nextCursor": "previous"}

        with patch.object(manager.history, "transcript", side_effect=delayed):
            hold.set()
            token = (await self.a.get(path)).json()["nextCursor"]
            observed.clear()
            hold.clear()
            first = asyncio.create_task(self.a.get(path))
            others = []
            try:
                async with asyncio.timeout(2):
                    while not observed:
                        await asyncio.sleep(0.005)
                invalid = await self.a.get(path, params={"cursor": "invalid"})
                self.assertEqual(invalid.status_code, 409)
                others = [
                    asyncio.create_task(self.a.get(path, params={"archived": True})),
                    asyncio.create_task(self.a.get(path, params={"cursor": token})),
                    asyncio.create_task(self.a.get(self.base + "/threads/another/transcript")),
                ]
                async with asyncio.timeout(2):
                    while len(observed) < 4:
                        await asyncio.sleep(0.005)
                self.assertCountEqual(
                    observed,
                    [(T, None, False), (T, None, True), (T, "previous", False), ("another", None, False)],
                )
                for task in others:
                    task.cancel()
                await asyncio.gather(*others, return_exceptions=True)
                manager.changed()
                others.append(asyncio.create_task(self.a.get(path)))
                async with asyncio.timeout(2):
                    while len(observed) < 5:
                        await asyncio.sleep(0.005)
            finally:
                hold.set()
                await asyncio.gather(first, *others, return_exceptions=True)
        self.assertFalse(self.budget.targets)

    async def test_cancelling_last_transcript_reader_never_attaches_reopen_to_retiring_task(self):
        path = self.base + f"/threads/{T}/transcript"
        closed, started, retiring = asyncio.Event(), asyncio.Event(), asyncio.Event()
        release = asyncio.Event()

        async def closing(thread_id, cursor, *, archived):
            if not started.is_set():
                started.set()
                try:
                    await asyncio.Future()
                except asyncio.CancelledError:
                    retiring.set()
                    await release.wait()
                    raise
            return {"turns": [], "nextCursor": None}

        async with self.browser(closed) as browser:
            with patch.object(self.entry.manager.history, "transcript", side_effect=closing) as operation:
                first = asyncio.create_task(browser.get(path))
                try:
                    await asyncio.wait_for(started.wait(), 2)
                    closed.set()
                    await asyncio.wait_for(retiring.wait(), 2)
                    reopened = await asyncio.wait_for(self.a.get(path), 2)
                    self.assertEqual(reopened.status_code, 200)
                    self.assertEqual(operation.await_count, 2)
                finally:
                    release.set()
                    closed.set()
                    await asyncio.gather(first, return_exceptions=True)
        self.assertFalse(self.budget.targets)
