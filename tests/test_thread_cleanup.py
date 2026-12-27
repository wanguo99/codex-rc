"""Derived preferences must not determine the outcome of a native deletion."""

import asyncio
import json
import sqlite3
import threading
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from codex_rc.server.personal import personal_db
from codex_rc.server import preferences, thread_preferences
from codex_rc.domain import Conflict
from test_commercial_writes_receipts import WriteFixture
from test_sessions import T


class ThreadCleanupTests(WriteFixture):
    def assert_removed(self):
        manager = self.entry.manager
        self.assertNotIn(T, manager.states)
        self.assertNotIn(T, manager.verified)
        self.assertNotIn(T, manager.created_here)
        self.assertIn(T, manager.removed_at)

    async def send_deletion(self):
        await self.wire.q.put(json.dumps({"method": "thread/deleted", "params": {"threadId": T}}))

    @staticmethod
    def pin_body(view):
        return dict(
            connectionEpoch=view["epoch"], scope=view["scope"], revision=view["revision"], data=dict(pins=[T])
        )

    async def pin(self, target):
        path = f"/api/v2/targets/{target}/preferences"
        view = (await self.a.get(path)).json()
        result = await self.a.patch(path, json=self.pin_body(view))
        self.assertEqual(result.status_code, 200)
        return result.json()

    async def delete_during_validation(self, *, reading):
        path = self.base + "/preferences"
        view = (await self.a.get(path)).json()
        body = self.pin_body(view)
        if reading:
            path = self.thread + f"/reading?scope={view['scope']}&epoch={self.epoch}"
            body = dict(
                revision=0,
                mark=dict(turn="turn", item="item", width=300, offset=0, pages=1, block=1, fraction=0),
            )
        call = self.entry.rpc.call

        async def stale_reply(method, params, *args, **kwargs):
            result = await call(method, params, *args, **kwargs)
            if (
                method == "thread/list"
                and params.get("includedThreadIds") == [T]
                and not params.get("archived")
            ):
                self.wire.deleted.add(T)
                await self.send_deletion()
                await call("account/read", {"refreshToken": False}, timeout=1)
                await self.runtime.thread_cleanup.drain()
            return result

        with patch.object(self.entry.rpc, "call", stale_reply):
            reply = await self.a.patch(path, json=body)
        self.assert_removed()
        self.assertEqual(reply.status_code, 409, reply.text)
        with personal_db(self.repo.path) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM reading").fetchone())
        with self.repo.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM central_preferences").fetchone())

    async def test_deleted_before_first_pin_commit_cannot_be_restored_by_stale_list(self):
        await self.delete_during_validation(reading=False)

    async def pin_during_personal_lock(self, during=None, *, hold=0):
        path = self.base + "/preferences"
        view = (await self.a.get(path)).json()
        checking = asyncio.Event()

        def observe(*args, **kwargs):
            checking.set()
            return personal_db(*args, **kwargs)

        with patch.object(preferences, "personal_db", side_effect=observe) as opened:
            with personal_db(self.repo.path) as blocker:
                blocker.execute("BEGIN EXCLUSIVE")
                attempt = asyncio.create_task(self.a.patch(path, json=self.pin_body(view)))
                await asyncio.wait_for(checking.wait(), 2)
                if during:
                    during(blocker, view)
                if hold:
                    await asyncio.sleep(hold)
            reply = await attempt
        return reply, opened.call_count

    async def test_first_pin_retries_short_contention_before_writing_once(self):
        before = self.entry.manager.preferences_revision
        reply, reads = await self.pin_during_personal_lock()
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reads, 2)
        self.assertEqual(reply.json()["revision"], 1)
        self.assertEqual(reply.json()["data"]["pins"], [T])
        self.assertEqual(self.entry.manager.preferences_revision, before + 1)

    async def test_first_pin_rechecks_deletion_record_after_contention(self):
        def deleted(db, view):
            db.execute(
                "INSERT INTO thread_deletions VALUES (?,?,?,?,?,?,0)",
                (
                    self.target,
                    view["scope"],
                    T,
                    self.identity.workspace_id,
                    self.identity.user_id,
                    self.epoch,
                ),
            )

        reply, reads = await self.pin_during_personal_lock(deleted)
        self.assertEqual((reply.status_code, reads), (409, 2))
        with self.repo.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM central_preferences").fetchone())

    async def test_first_pin_can_outlast_slow_personal_store_initialization(self):
        before = self.entry.manager.preferences_revision
        reply, _ = await self.pin_during_personal_lock(hold=0.15)
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()["revision"], 1)
        self.assertEqual(self.entry.manager.preferences_revision, before + 1)

    async def test_first_pin_rechecks_revision_after_contention(self):
        def peer_write(_db, view):
            with self.repo.db(write=True) as auth:
                auth.execute(
                    """INSERT INTO central_preferences VALUES (?,?,?,?,1,'{}')""",
                    (self.target, self.identity.workspace_id, self.identity.user_id, view["scope"]),
                )

        reply, reads = await self.pin_during_personal_lock(peer_write)
        self.assertEqual((reply.status_code, reads), (409, 1))
        view = (await self.a.get(self.base + "/preferences")).json()
        self.assertEqual((view["revision"], view["data"]["pins"]), (1, []))

    async def test_first_pin_rechecks_login_after_contention(self):
        def revoke(_db, _view):
            with self.repo.db(write=True) as auth:
                auth.execute("DELETE FROM web_sessions WHERE user_id=?", (self.identity.user_id,))

        reply, reads = await self.pin_during_personal_lock(revoke)
        self.assertEqual((reply.status_code, reads), (403, 1))
        with self.repo.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM central_preferences").fetchone())

    async def test_first_pin_rechecks_account_after_contention(self):
        def switch(_db, _view):
            self.wire.account_id = "other-fixture-account"

        reply, reads = await self.pin_during_personal_lock(switch)
        self.assertEqual((reply.status_code, reads), (409, 1))
        with self.repo.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM central_preferences").fetchone())

    async def test_first_pin_does_not_retry_unrelated_store_failures(self):
        path = self.base + "/preferences"
        body = self.pin_body((await self.a.get(path)).json())
        error = HTTPException(503, "fixture failure")
        error.__cause__ = sqlite3.OperationalError("fixture unavailable")
        with patch.object(preferences, "personal_db", side_effect=error) as opened:
            reply = await self.a.patch(path, json=body)
        self.assertEqual((reply.status_code, opened.call_count), (503, 1))
        self.assertEqual((await self.a.get(path)).json()["revision"], 0)

    async def test_first_pin_rejects_persistent_contention_without_writing(self):
        path = self.base + "/preferences"
        body = self.pin_body((await self.a.get(path)).json())
        with (
            personal_db(self.repo.path) as blocker,
            patch.object(preferences, "personal_db", wraps=personal_db) as opened,
        ):
            blocker.execute("BEGIN EXCLUSIVE")
            reply = await self.a.patch(path, json=body)
        self.assertEqual((reply.status_code, opened.call_count), (503, 3))
        self.assertEqual((await self.a.get(path)).json()["revision"], 0)

    async def test_deleted_before_first_reading_commit_cannot_be_restored_by_stale_list(self):
        await self.delete_during_validation(reading=True)

    async def test_invalidated_account_cannot_enqueue_a_late_deletion(self):
        await self.pin(self.target)
        await self.wire.q.put(json.dumps({"method": "account/updated", "params": {}}))
        with patch.object(self.runtime.thread_cleanup, "enqueue") as enqueue:
            await self.send_deletion()
            await self.entry.rpc.call("account/read", {"refreshToken": False}, timeout=1)
            self.assertFalse(self.entry.manager.synchronized)
            enqueue.assert_not_called()

    async def test_unidentified_native_account_never_cleans_all_accounts_on_a_target(self):
        view = await self.pin(self.target)
        self.entry.usage.cache.clear()
        self.entry.manager.on_thread_deleted(T)
        await self.runtime.thread_cleanup.drain()
        self.assertEqual((await self.a.get(self.base + "/preferences")).json(), view)

    async def test_queue_bound_coalesces_only_matching_thread_and_scope(self):
        await self.pin(self.target)
        cleanup = self.runtime.thread_cleanup
        with (
            self.assertLogs(thread_preferences.log, level="WARNING"),
            patch.object(thread_preferences, "remove_thread_preferences", return_value=(set(), 0)) as remove,
        ):
            for index in range(1025):
                cleanup.enqueue(self.target, str(index))
            cleanup.enqueue(self.target, "0")
            self.assertEqual(len(cleanup.pending), 1024)
            await cleanup.drain()
        self.assertFalse(cleanup.pending)
        self.assertEqual(self.runtime.observations["threadCleanupFailed"], 1)
        remove.assert_called_once()

    async def test_pending_cleanup_stays_with_original_account_after_reconnection(self):
        original = await self.pin(self.target)
        started, release = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()
        remove = thread_preferences.remove_thread_preferences
        factory = self.runtime.transport_factory

        def pause(*args):
            loop.call_soon_threadsafe(started.set)
            if not release.wait(8):
                raise TimeoutError()
            return remove(*args)

        def other_account(*args, **kwargs):
            wire = factory(*args, **kwargs)
            wire.account_id = "other-fixture-account"
            return wire

        with patch.object(thread_preferences, "remove_thread_preferences", pause):
            try:
                await self.send_deletion()
                await asyncio.wait_for(started.wait(), 2)
                await self.runtime.stop(self.target)
                with patch.object(self.runtime, "transport_factory", other_account):
                    body = dict(method="password", password="fixture", operationId=str(uuid4()))
                    result = await self.a.post(self.base + "/connect", json=body)
                    self.assertEqual(result.status_code, 202)
                async with asyncio.timeout(3):
                    while not self.runtime.active[self.target].online:
                        await asyncio.sleep(0.01)
                current = self.runtime.active[self.target].manager
                latest = await self.pin(self.target)
                self.assertNotEqual(latest["scope"], original["scope"])
                self.assertNotEqual(latest["epoch"], original["epoch"])
                revision = current.preferences_revision
                with personal_db(self.repo.path) as db:
                    db.executemany(
                        "INSERT INTO reading VALUES(?,?,?,0,1,NULL)",
                        ((self.target, row["scope"], T) for row in (original, latest)),
                    )
            finally:
                release.set()
            await self.runtime.thread_cleanup.drain()
        self.assertEqual(current.preferences_revision, revision)
        self.assertEqual((await self.a.get(self.base + "/preferences")).json(), latest)
        with personal_db(self.repo.path) as db:
            self.assertEqual(db.execute("SELECT scope FROM reading").fetchall(), [(latest["scope"],)])
        with self.repo.db() as db:
            old = db.execute(
                "SELECT data FROM central_preferences WHERE account_scope=?", (original["scope"],)
            ).fetchone()
            self.assertEqual(json.loads(old["data"])["pins"], [])

    async def test_invalid_preference_in_one_target_does_not_block_other_targets(self):
        for target in self.ids:
            await self.pin(target)
        with self.repo.db(write=True) as db:
            db.execute("UPDATE central_preferences SET data='broken' WHERE target_id=?", (self.target,))
        with self.assertLogs(thread_preferences.log, level="WARNING"):
            for target in self.ids:
                self.runtime.active[target].manager.on_thread_deleted(T)
            await self.runtime.thread_cleanup.drain()
        other = await self.a.get(f"/api/v2/targets/{self.ids[1]}/preferences")
        self.assertEqual(other.json()["data"]["pins"], [])
        self.assertEqual(self.runtime.observations["threadCleanupFailed"], 1)
        self.assertEqual(self.runtime.observations["threadCleanupRetries"], 0)

    async def test_event_callback_failure_keeps_reader_alive_and_state_invalidated(self):
        await self.attach()
        manager = self.entry.manager
        manager.created_here.add(T)
        revision = manager.catalog_revision
        observed = []

        def broken_callback(ident):
            observed.append((ident, manager.catalog_revision, manager.removed_at.get(ident)))
            raise sqlite3.OperationalError("synthetic cleanup fault")

        with patch.object(manager, "on_thread_deleted", broken_callback):
            await self.send_deletion()
            reply = await self.entry.rpc.call("account/read", {"refreshToken": False}, timeout=1)
        self.assertTrue(reply["account"])
        self.assertFalse(self.entry.rpc.closed.is_set())
        self.assert_removed()
        self.assertEqual(observed, [(T, revision + 1, manager.removed_at[T])])

    async def test_locked_personal_store_retries_off_loop_and_coalesces_deletions(self):
        await self.attach()
        manager = self.entry.manager
        manager.created_here.add(T)
        route = self.base + "/preferences"
        view = (await self.a.get(route)).json()
        body = {
            "connectionEpoch": self.epoch,
            "scope": view["scope"],
            "revision": view["revision"],
            "data": {"pins": [T], "manualOrder": [T], "seen": {T: "a" * 24}},
        }
        saved = (await self.a.patch(route, json=body)).json()
        revision = manager.preferences_revision
        with personal_db(self.repo.path) as db:
            db.executemany(
                "INSERT INTO reading VALUES(?,?,?,0,1,NULL)",
                ((target, view["scope"], T) for target in self.ids),
            )
        with self.repo.db(write=True) as db:
            who = self.identity
            db.execute(
                "INSERT INTO central_push_subscriptions VALUES(?,?,'endpoint','fixture')",
                (who.device_id, who.user_id),
            )
            db.execute(
                "INSERT INTO central_push_mutes VALUES(?,?,?,?,?,?)",
                (who.device_id, who.workspace_id, who.user_id, self.target, T, view["scope"]),
            )

        cleanup = self.runtime.thread_cleanup
        with self.assertLogs(thread_preferences.log, level="WARNING"):
            with personal_db(self.repo.path) as lock:
                lock.execute("BEGIN IMMEDIATE")
                await self.send_deletion()
                await self.send_deletion()
                await self.entry.rpc.call("account/read", {"refreshToken": False}, timeout=0.5)
                self.assert_removed()
                self.assertEqual(cleanup.pending, {(cleanup.current_scope(self.entry), T)})
                self.assertEqual(manager.preferences_revision, revision)
                async with asyncio.timeout(3):
                    while not self.runtime.observations["threadCleanupRetries"]:
                        await asyncio.sleep(0.01)
            await cleanup.drain()
        self.assertFalse(self.entry.rpc.closed.is_set())
        self.assertFalse(cleanup.pending)
        self.assertEqual(manager.preferences_revision, revision + 1)
        manager.on_thread_deleted(T)
        await cleanup.drain()
        self.assertEqual(manager.preferences_revision, revision + 1)
        cleaned = (await self.a.get(route)).json()
        self.assertEqual(cleaned["revision"], saved["revision"] + 1)
        self.assertEqual(cleaned["data"], {"pins": [], "manualOrder": [], "seen": {}})
        with personal_db(self.repo.path) as db:
            self.assertEqual(db.execute("SELECT target FROM reading").fetchall(), [(self.ids[1],)])
        with self.repo.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM central_push_mutes").fetchone())
        self.assertFalse(self.calls("thread/delete"))

    async def test_explicit_delete_confirmed_even_when_cleanup_exhausts_and_shutdown_drains(self):
        body = self.body(confirmId=T)
        manager = self.entry.manager
        scope = await manager.read_scope(T)
        self.assertFalse(scope.live)
        cleanup = self.runtime.thread_cleanup
        with (
            self.assertLogs(thread_preferences.log, level="WARNING"),
            patch.object(
                thread_preferences, "remove_thread_preferences", side_effect=sqlite3.OperationalError
            ) as remove,
        ):
            result = await self.a.request("DELETE", self.thread, json=body)
            self.assertEqual(result.json()["state"], "confirmed", result.text)
            self.assert_removed()
            with self.assertRaises(Conflict):
                manager.validate_read(scope)
            previous = manager.removed_at[T]
            await self.send_deletion()
            await self.entry.rpc.call("account/read", {"refreshToken": False}, timeout=1)
            self.assertGreater(manager.removed_at[T], previous)
            self.assertEqual((await self.a.request("DELETE", self.thread, json=body)).json(), result.json())
            await self.runtime.close()
        self.assertIsNone(cleanup.worker)
        self.assertFalse(cleanup.pending)
        self.assertEqual(remove.call_count, 3)
        self.assertEqual(self.runtime.observations["threadCleanupFailed"], 1)
        counts = self.app.state.operational_counts()
        self.assertEqual(counts["threadCleanupFailed"], 1)
        self.assertEqual(counts["threadCleanupRetries"], 2)
        self.assertEqual(self.calls("thread/delete"), [{"threadId": T}])
