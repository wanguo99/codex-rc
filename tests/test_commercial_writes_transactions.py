"""Contended SQLite writes must never stall the synthetic second target."""

import asyncio
from contextlib import closing
import sqlite3
from threading import Event, Thread
from time import monotonic
from unittest.mock import patch

from test_commercial_writes_receipts import WriteFixture
from test_sessions import T


class TransactionTests(WriteFixture):
    async def hold_lock(self, duration=0.6, *, revoke=False):
        acquired, release = Event(), Event()

        def hold():
            with closing(sqlite3.connect(self.repo.path, timeout=1)) as db:
                db.execute("BEGIN IMMEDIATE")
                if revoke:
                    db.execute("UPDATE devices SET revoked_at=1 WHERE id=?", (self.identity.device_id,))
                acquired.set()
                release.wait(duration)
                db.commit()

        thread = Thread(target=hold)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(release.set)
        self.assertTrue(await asyncio.to_thread(acquired.wait, 1))
        return release

    async def test_lock_600ms_allows_heartbeat_and_second_target_read(self):
        path = f"/api/v2/targets/{self.ids[1]}/threads/{T}/control"
        begin = monotonic()
        self.assertEqual((await self.a.get(path)).status_code, 200)
        baseline = monotonic() - begin
        await self.hold_lock()
        start = monotonic()
        request = asyncio.create_task(self.a.post(self.thread + "/resume", json=self.body()))
        await asyncio.sleep(0.02)
        heartbeat = monotonic() - start
        read = await self.a.get(path)
        elapsed = monotonic() - start
        result = await request
        self.assertEqual(read.status_code, 200, read.text)
        self.assertEqual(result.json()["state"], "confirmed")
        self.assertLess(heartbeat, 0.30)
        self.assertLess(elapsed, max(0.45, baseline * 3))
        writer = self.app.state.operation_journal.writer
        longest = max(writer.timings, key=lambda sample: sample.lock)
        self.assertGreater(longest.lock, 0.35)
        self.assertGreaterEqual(longest.transaction, 0)
        self.assertGreaterEqual(longest.queue, 0)
        self.assertEqual(writer.in_flight, 0)

    async def test_revoke_while_waiting_for_lock_prevents_registration_and_dispatch(self):
        await self.hold_lock(0.25, revoke=True)
        result = await self.a.post(self.thread + "/resume", json=self.body())
        self.assertEqual(result.status_code, 403, result.text)
        self.assertFalse(self.calls("thread/resume"))
        with self.repo.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_operations").fetchone()[0], 0)

    async def test_cancel_waiting_and_queued_admission_never_sends(self):
        writer = self.app.state.operation_journal.writer
        # Start contention after both HTTP requests reach journal admission.
        # Fixture setup and authentication are not part of the lock deadline.
        ready = asyncio.Barrier(3)
        proceed = asyncio.Event()
        run = writer.run

        async def admit(fn, *args, **kwargs):
            if fn == self.app.state.operation_journal.begin:
                await ready.wait()
                await proceed.wait()
            return await run(fn, *args, **kwargs)

        with patch.object(writer, "run", admit):
            tasks = [
                asyncio.create_task(self.a.post(self.thread + "/resume", json=self.body())) for _ in range(2)
            ]
            release = None
            try:
                await asyncio.wait_for(ready.wait(), 5)
                release = await self.hold_lock(2)
                proceed.set()
                async with asyncio.timeout(1):
                    while writer.in_flight < 2:
                        await asyncio.sleep(0.005)
                self.assertTrue(writer.gate.locked())
            finally:
                for task in tasks:
                    task.cancel()
                results = await asyncio.gather(*tasks, return_exceptions=True)
                if release is not None:
                    release.set()
        self.assertTrue(all(isinstance(result, asyncio.CancelledError) for result in results))
        await asyncio.wait_for(writer.drained.wait(), 1)
        self.assertEqual(writer.in_flight, 0)
        self.assertFalse(self.calls("thread/resume"))
        with self.repo.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM central_operations").fetchone()[0], 0)

    async def test_started_transaction_reaches_rollback_before_releasing_permit(self):
        writer = self.app.state.operation_journal.writer
        entered, release = Event(), Event()

        def transaction(db):
            db.execute("UPDATE targets SET label='not-committed' WHERE id=?", (self.target,))
            entered.set()
            release.wait(1)

        work = asyncio.create_task(writer.run(transaction))
        self.assertTrue(await asyncio.to_thread(entered.wait, 1))
        work.cancel()
        await asyncio.sleep(0.025)
        self.assertEqual(writer.in_flight, 1)
        self.assertFalse(work.done())
        release.set()
        with self.assertRaises(asyncio.CancelledError):
            await work
        self.assertEqual(writer.in_flight, 0)
        with self.repo.db(write=True) as db:
            self.assertNotEqual(
                db.execute("SELECT label FROM targets WHERE id=?", (self.target,)).fetchone()[0],
                "not-committed",
            )

    async def test_queue_overflow_timeout_and_shutdown_cannot_run_later(self):
        writer = self.app.state.operation_journal.writer
        release = await self.hold_lock(2)
        entered = []

        def transaction(_):
            entered.append(True)

        with patch.object(writer, "max_pending", 2), patch.object(writer, "queue_timeout", 0.05):
            first = asyncio.create_task(writer.run(transaction))
            second = asyncio.create_task(writer.run(transaction))
            await asyncio.sleep(0.01)
            with self.assertRaises(sqlite3.OperationalError):
                await writer.run(transaction)
            with self.assertRaises(sqlite3.OperationalError):
                await second
            await writer.close()
            with self.assertRaises(sqlite3.OperationalError):
                await first
            with self.assertRaises(sqlite3.OperationalError):
                await writer.run(transaction)
        release.set()
        self.assertFalse(entered)
        self.assertEqual(writer.in_flight, 0)

    async def test_lock_timeout_releases_writer_and_never_dispatches(self):
        writer = self.app.state.operation_journal.writer
        release = await self.hold_lock(2)
        with patch.object(writer, "lock_timeout", 0.08):
            response = await self.a.post(self.thread + "/resume", json=self.body())
        self.assertEqual(response.status_code, 503)
        self.assertNotEqual(response.json().get("phase"), "before_dispatch")
        release.set()
        self.assertEqual(writer.in_flight, 0)
        self.assertFalse(self.calls("thread/resume"))
        self.assertEqual(
            (await self.a.post(self.thread + "/resume", json=self.body())).json()["state"], "confirmed"
        )
