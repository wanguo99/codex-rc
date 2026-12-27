"""Explicitly dismiss only synthetic RC async questions. No native writes."""

import asyncio
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import HTTPException

from codex_rc import async_questions
from codex_rc.domain import Conflict
from codex_rc.server import question_dismissals
from codex_rc.server.personal import personal_db
from codex_rc.server.preferences import PreferenceService
from codex_rc.server.thread_store import ThreadStore
from test_async_questions import question
from test_commercial_writes_receipts import WriteFixture
from test_sessions import T


class QuestionDismissalTests(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.prompt = question("unique-native-id", ("Private title", "Another"))

    def emit(self, item=None):
        manager = self.entry.manager
        manager.event(
            {
                "method": "item/completed",
                "params": {"threadId": T, "turnId": "latest", "item": item or self.prompt},
            },
            manager.last_seq + 1,
        )
        return manager.require(T)

    async def reconnect(self):
        await self.runtime.stop(self.target)
        # Replace the store object too. Only committed personal data remains.
        service = PreferenceService(self.runtime, self.runtime.thread_store.key)
        self.runtime.thread_store = ThreadStore(service)
        body = dict(method="password", password="fixture", operationId=str(uuid4()))
        response = await self.a.post(self.base + "/connect", json=body)
        self.assertEqual(response.status_code, 202, response.text)
        self.entry = self.runtime.active[self.target]
        await asyncio.wait_for(self.entry.verification_done.wait(), 3)
        self.assertTrue(self.entry.online)
        self.epoch = self.entry.manager.epoch
        self.wire = self.wires["alpha"]

    async def dismiss(self, state, req, before_send):
        async with state.lock:
            await self.runtime.thread_store.dismiss(self.entry, state, req, before_send)

    def markers(self):
        with personal_db(self.repo.path) as db:
            return db.execute("SELECT marker FROM thread_dismissals").fetchall()

    async def test_reconnect_filters_history_and_events_before_notification(self):
        await self.attach()
        state = self.emit()
        first, second = state.async_pending.values()
        before = self.entry.manager.revision
        claim = Mock()
        await self.dismiss(state, first, claim)
        claim.assert_called_once_with()
        self.assertGreater(self.entry.manager.revision, before)
        self.assertEqual(state.summary()["pendingKeys"], [second.key])
        self.assertFalse(state.answered_questions)
        self.assertFalse(self.calls("turn/start") or self.calls("turn/steer") or self.wire.responses)
        [(marker,)] = self.markers()
        self.assertEqual(len(marker), 32)
        path = self.repo.path.with_name(self.repo.path.name + ".personal.sqlite3")
        for secret in (b"Private title", b"unique-native-id", first.key.encode()):
            self.assertNotIn(secret, path.read_bytes())
        await self.reconnect()
        await self.attach()
        state = self.entry.manager.require(T)
        state.hydrate({"data": [{"id": "latest", "items": [self.prompt]}]})
        self.assertEqual(state.summary()["pendingKeys"], [second.key])
        with patch.object(self.entry.manager, "on_notice") as notice:
            self.emit()
            notice.assert_called_once_with(T, "question", second.key)
        self.assertEqual(state.summary()["pendingKeys"], [second.key])
        self.assertFalse(state.answered_questions)
        self.emit(question("unique-native-id", ("Revised", "Another")))
        self.assertEqual(len(state.async_pending), 2)
        self.assertFalse(self.calls("turn/start") or self.calls("turn/steer") or self.wire.responses)

    async def test_different_account_or_target_config_cannot_inherit_a_skip(self):
        await self.attach()
        state = self.emit()
        await self.dismiss(state, next(iter(state.async_pending.values())), Mock())
        await self.reconnect()
        self.wire.account_id = "second-owner"
        await self.attach()
        self.assertEqual(len(self.emit().async_pending), 2)
        await self.reconnect()
        with self.repo.db(write=True) as db:
            db.execute("UPDATE targets SET config_revision=config_revision+1 WHERE id=?", (self.target,))
        self.runtime.thread_store.scope(self.entry)
        await self.attach()
        self.assertEqual(len(self.emit().async_pending), 2)

    async def test_accountless_skip_survives_reattach_only_in_the_same_epoch(self):
        self.wire.account_type = "apiKey"
        await self.attach()
        state = self.emit()
        first, second = state.async_pending.values()
        await self.dismiss(state, first, Mock())
        self.assertEqual(self.markers(), [])
        self.entry.manager.remove_thread(T, deleted=False)
        await self.attach()
        self.assertEqual(self.emit().summary()["pendingKeys"], [second.key])
        await self.reconnect()
        self.wire.account_type = "apiKey"
        await self.attach()
        self.assertEqual(len(self.emit().async_pending), 2)
        self.assertEqual(self.markers(), [])

    async def test_failed_claim_or_changed_card_never_disappears(self):
        await self.attach()
        state = self.emit()
        req = next(iter(state.async_pending.values()))
        invalid = Mock(side_effect=Conflict("changed"))
        with self.assertRaises(Conflict):
            await self.dismiss(state, req, invalid)
        invalid.assert_called_once()
        self.assertEqual(self.markers(), [])
        self.assertIs(state.async_pending[req.key], req)
        claim = Mock()
        req.submitted = True
        with self.assertRaises(Conflict):
            await self.dismiss(state, req, claim)
        req.submitted = False
        self.emit(question("unique-native-id", ("Updated", "Another")))
        with self.assertRaises(Conflict):
            await self.dismiss(state, req, claim)
        claim.assert_not_called()
        self.assertEqual(len(state.async_pending), 2)
        self.assertFalse(self.markers())

    async def test_busy_writer_rechecks_the_card_before_claiming(self):
        await self.attach()
        state = self.emit()
        req = next(iter(state.async_pending.values()))
        claim = Mock()
        with personal_db(self.repo.path) as db:
            db.execute("BEGIN IMMEDIATE")
            attempt = asyncio.create_task(self.dismiss(state, req, claim))
            await asyncio.sleep(0)
            self.assertFalse(attempt.done())
            self.emit(question("unique-native-id", ("Changed while saving", "Another")))
        with self.assertRaises(Conflict):
            await attempt
        claim.assert_not_called()
        self.assertEqual(state.async_pending[req.key].question["question"], "Changed while saving")
        self.assertFalse(self.markers())

    async def test_failed_commit_keeps_the_question_and_never_replays_the_claim(self):
        await self.attach()
        state = self.emit()
        req = next(iter(state.async_pending.values()))
        claim = Mock()
        with personal_db(self.repo.path) as db:
            db.execute("""CREATE TRIGGER fail_write BEFORE INSERT ON thread_dismissals
                          BEGIN SELECT RAISE(ABORT, 'fixture failure'); END""")
        with self.assertRaises(HTTPException):
            await self.dismiss(state, req, claim)
        claim.assert_called_once()
        self.assertIs(state.async_pending[req.key], req)
        self.assertFalse(self.markers())

    async def test_oldest_marker_expires_per_thread_in_memory_and_on_disk(self):
        await self.attach()
        items = [question(str(i)) for i in range(3)]
        with (
            patch.object(async_questions, "MAX_DISMISSALS", 2),
            patch.object(question_dismissals, "MAX_DISMISSALS", 2),
        ):
            for item in items:
                state = self.emit(item)
                await self.dismiss(state, next(iter(state.async_pending.values())), Mock())
            self.assertEqual(len(self.markers()), 2)
            self.assertEqual(len(state.dismissed_questions.markers), 2)
            await self.reconnect()
            await self.attach()
            for item in items:
                state = self.emit(item)
            self.assertEqual([q.item_id for q in state.async_pending.values()], ["0"])

    async def test_deleted_thread_never_restores_or_recreates_markers(self):
        await self.attach()
        state = self.emit()
        first, second = state.async_pending.values()
        await self.dismiss(state, first, Mock())
        self.entry.manager.remove_thread(T, deleted=True)
        await self.runtime.thread_cleanup.drain()
        self.assertEqual(self.markers(), [])
        await self.reconnect()
        # The synthetic daemon still reports T. The tombstone must win.
        await self.attach()
        state = self.emit()
        claim = Mock()
        with self.assertRaises(Conflict):
            await self.dismiss(state, state.async_pending[second.key], claim)
        claim.assert_not_called()
        self.assertFalse(self.markers())

    async def test_no_storage_access_on_replayed_items_and_failed_read_keeps_questions(self):
        await self.attach()
        state = self.emit()
        await self.dismiss(state, next(iter(state.async_pending.values())), Mock())
        await self.reconnect()
        with patch.object(question_dismissals, "_load", side_effect=TimeoutError) as read:
            await self.attach()
            read.assert_called_once()
            self.assertEqual(len(self.emit().async_pending), 2)
            for _ in range(10):
                self.emit()
            read.assert_called_once()
