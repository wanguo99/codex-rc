"""Synthetic per-owner state, permanent deletion and crash recovery."""

import asyncio
import sqlite3
from unittest.mock import patch
from uuid import uuid4

from codex_rc.domain import StaleScope
from codex_rc.server import thread_preferences
from codex_rc.server.personal import personal_db
from codex_rc.usage import NativeAccountChanged
from test_commercial_writes_receipts import WriteFixture
from test_personal_sync import APPEARANCE, SETTINGS
from test_sessions import T, OTHER


class ThreadStoreTests(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.store = self.runtime.thread_store
        await self.entry.usage.account_scope()
        self.scope = self.store.scope(self.entry)
        self.assertTrue(self.scope.account)

    async def reconnect(self):
        await self.runtime.stop(self.target)
        body = dict(method="password", password="fixture", operationId=str(uuid4()))
        response = await self.a.post(self.base + "/connect", json=body)
        self.assertEqual(response.status_code, 202, response.text)
        self.entry = self.runtime.active[self.target]
        await asyncio.wait_for(self.entry.verification_done.wait(), 3)
        self.assertTrue(self.entry.online)
        self.wire = self.wires["alpha"]

    async def test_terminal_instance_identity_ordering_and_scope(self):
        store, scope = self.store, self.scope
        first, replacement = "a" * 32, "b" * 32
        self.assertTrue(await store.save_terminal(scope, T, 1, first, "active", 100, expected_instance=None))
        self.assertFalse(await store.save_terminal(scope, T, 1, first, "idle", 90))
        self.assertTrue(await store.save_terminal(scope, T, 1, first, "ended", 120, expected_instance=first))
        self.assertFalse(await store.save_terminal(scope, T, 1, first, "active", 123))
        self.assertTrue(await store.save_terminal(scope, T, 1, replacement, "idle", 130))
        self.assertFalse(await store.save_terminal(scope, T, 1, first, "ended", 134, expected_instance=first))
        self.assertTrue(await store.save_terminal(scope, T, 2, first, "active", 145))
        self.assertTrue(await store.has_terminals(scope, [T]))
        self.assertFalse(await store.has_terminals(scope, [OTHER]))
        expected = {
            T: [
                dict(slot=1, instance=replacement, state="idle", confirmedAt=130),
                dict(slot=2, instance=first, state="active", confirmedAt=145),
            ]
        }
        self.assertEqual(await store.load_terminals(scope, [T, OTHER]), expected)
        self.assertEqual(await store.load_terminals(store.scope(self.runtime.active[self.ids[1]]), [T]), {})
        await self.reconnect()
        with self.assertRaises(StaleScope):
            await store.load_terminals(scope, [T])
        self.assertTrue(await store.has_terminals(store.scope(self.entry), [T]))
        self.assertEqual(await store.load_terminals(store.scope(self.entry), [T]), {})
        await self.entry.usage.account_scope()
        current = store.scope(self.entry)
        self.assertEqual(await store.load_terminals(current, [T]), expected)
        self.wire.account_id = "other-account"
        self.entry.usage.cache.clear()
        with self.assertRaises(StaleScope):
            await self.entry.usage.account_scope()
        self.assertFalse(self.entry.manager.connected)
        await self.reconnect()
        self.wire.account_id = "other-account"
        await self.entry.usage.account_scope()
        other = store.scope(self.entry)
        self.assertNotEqual(current.account, other.account)
        self.assertEqual(await store.load_terminals(other, [T]), {})
        with self.assertRaises(StaleScope):
            await store.save_terminal(current, T, 1, replacement, "active", 170)
        with self.repo.db(write=True) as db:
            db.execute("UPDATE targets SET config_revision=config_revision+1 WHERE id=?", (self.target,))
        self.assertFalse(await store.has_terminals(store.scope(self.entry), [T]))

    async def test_accountless_terminals_are_in_memory_only(self):
        self.wire.account_type = "apiKey"
        with self.assertRaises(NativeAccountChanged):
            await self.entry.usage.account_identity(fresh=True, allow_accountless=True)
        self.assertFalse(self.entry.manager.connected)
        await self.reconnect()
        self.assertNotEqual(self.epoch, self.entry.manager.epoch)
        self.wire.account_type = "apiKey"
        self.assertEqual(await self.entry.usage.account_identity(allow_accountless=True), "apiKey")
        scope = self.store.scope(self.entry)
        self.assertIsNone(scope.account)
        self.assertTrue(await self.store.save_terminal(scope, T, 2, "a" * 32, "idle", 30))
        self.assertIn(T, await self.store.load_terminals(scope, [T]))
        self.assertFalse(await self.store.has_terminals(scope, [T]))
        self.entry.manager.remove_thread(T, deleted=False)
        self.assertIn(T, await self.store.load_terminals(scope, [T]))
        await self.reconnect()
        self.assertEqual(await self.store.load_terminals(self.store.scope(self.entry), [T]), {})
        with personal_db(self.repo.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM thread_terminals").fetchone(), (0,))

    async def test_recovery_completes_two_stores_without_replaying_delete(self):
        await self.attach()
        mutes = [
            dict(target=self.target, threadId=T),
            dict(target=self.target, threadId=OTHER),
            dict(target=self.ids[1], threadId=T),
        ]
        body = dict(revision=0, settings=dict(SETTINGS, mutedSessions=mutes))
        saved = await self.a.put(APPEARANCE, json=body)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(await self.store.save_terminal(self.scope, T, 1, "a" * 32, "idle", 100))
        self.assertTrue(await self.store.save_terminal(self.scope, OTHER, 1, "b" * 32, "active", 120))
        preference = dict(
            connectionEpoch=self.epoch, scope=self.scope.account, revision=0, data=dict(pins=[T])
        )
        pinned = await self.a.patch(self.base + "/preferences", json=preference)
        self.assertEqual(pinned.status_code, 200, pinned.text)
        with (
            self.assertLogs(thread_preferences.log, level="WARNING"),
            patch.object(
                thread_preferences, "remove_thread_preferences", side_effect=sqlite3.OperationalError
            ),
        ):
            self.entry.manager.remove_thread(T, deleted=True)
            await self.runtime.thread_cleanup.drain()
        with personal_db(self.repo.path) as db:
            self.assertEqual(db.execute("SELECT thread,pending FROM thread_deletions").fetchall(), [(T, 1)])
        await self.reconnect()
        await self.entry.usage.account_scope()
        current = self.store.scope(self.entry)
        self.assertEqual(await self.store.load_terminals(current, [T]), {})
        self.assertFalse(await self.store.save_terminal(current, T, 1, "a" * 32, "active", 200))
        reloaded = thread_preferences.ThreadPreferenceCleanup(self.runtime, self.store.scope_key)
        with patch.object(reloaded, "mutes_changed") as notify:
            await reloaded.recover()
            await reloaded.drain()
            await reloaded.recover()
            await reloaded.drain()
            notify.assert_called_once()
            self.assertEqual(notify.call_args.args[1:], ({(self.target, T)}, 2))
        self.assertFalse(self.calls("thread/delete"))
        settings = (await self.a.get(APPEARANCE)).json()
        self.assertEqual(settings["revision"], 2)
        self.assertEqual(settings["settings"]["mutedSessions"], mutes[1:])
        with personal_db(self.repo.path) as db:
            self.assertEqual(db.execute("SELECT thread,pending FROM thread_deletions").fetchall(), [(T, 0)])
            self.assertEqual(db.execute("SELECT thread FROM thread_terminals").fetchall(), [(OTHER,)])
        self.assertFalse(await self.store.save_terminal(current, T, 1, "a" * 32, "idle", 201))
        view = (await self.a.get(self.base + "/preferences")).json()
        self.assertEqual(view["data"]["pins"], [])
        preference.update(revision=view["revision"], connectionEpoch=current.epoch)
        self.assertEqual((await self.a.patch(self.base + "/preferences", json=preference)).status_code, 409)
        path = self.thread + f"/reading?epoch={current.epoch}&scope={current.account}"
        self.assertEqual((await self.a.patch(path, json={"revision": 0, "mark": None})).status_code, 409)

    async def test_uncertain_or_other_account_mute_is_not_erased(self):
        await self.attach()
        mutes = [dict(target=self.target, threadId=T), dict(target=self.target, threadId=OTHER)]
        body = dict(revision=0, settings=dict(SETTINGS, mutedSessions=mutes))
        self.assertEqual((await self.a.put(APPEARANCE, json=body)).status_code, 200)
        self.wire.account_id = "other-account"
        self.entry.usage.cache.clear()
        with self.assertRaises(StaleScope):
            await self.entry.usage.account_scope()
        self.assertFalse(self.entry.manager.connected)
        await self.reconnect()
        self.wire.account_id = "other-account"
        await self.entry.usage.account_scope()
        self.entry.manager.remove_thread(T, deleted=True)
        self.entry.manager.remove_thread(OTHER, deleted=True)
        await self.runtime.thread_cleanup.drain()
        view = (await self.a.get(APPEARANCE)).json()
        self.assertEqual(view["revision"], 1)
        self.assertEqual(view["settings"]["mutedSessions"], mutes)
