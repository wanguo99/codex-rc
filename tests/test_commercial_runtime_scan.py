"""Malformed RPC, stale membership, and request ordering without a real daemon."""

import asyncio
import unittest
from unittest.mock import Mock, patch

from codex_rc.domain import APPROVAL_CONTEXT_BYTES, Conflict, ThreadState, approval_item
from codex_rc.rpc import RpcError
from codex_rc.sessions import SessionManager
from test_commercial_runtime_events import approval, resolved
from test_sessions import OTHER, T, metadata


class Native:
    def __init__(self):
        self.loaded = {None: {"data": [T, OTHER]}}
        self.catalog = {None: {"data": [metadata(), metadata(OTHER)]}}
        self.read = {T: {"thread": metadata()}, OTHER: {"thread": metadata(OTHER)}}
        self.attached = []
        self.pause = None
        self.reading = asyncio.Event()

    async def call(self, method, params):
        if method == "thread/loaded/list":
            return self.loaded[params["cursor"]]
        assert method == "thread/list"
        assert params["currentAccountOnly"] and not params["archived"]
        return self.catalog[params["cursor"]]

    async def request(self, method, params, *, before_send=None):
        ident = params["threadId"]
        if method == "thread/read":
            if ident == OTHER and self.pause:
                self.reading.set()
                await self.pause.wait()
            value = self.read[ident]
            if isinstance(value, Exception):
                raise value
            return value, 2
        assert method == "thread/resume"
        if before_send:
            before_send()
        self.attached.append(ident)
        return {**self.read[ident], "initialTurnsPage": {"data": []}}, 3


class ScanTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.m = SessionManager()
        self.native = self.m.rpc = Native()
        self.m.connected = True

    async def test_no_snapshot_published_until_all_metadata_has_returned(self):
        self.native.pause = asyncio.Event()
        task = asyncio.create_task(self.m.scan())
        try:
            await asyncio.wait_for(self.native.reading.wait(), 1)
            self.assertFalse(self.m.states or self.m.verified)
        finally:
            self.native.pause.set()
            await task
        self.assertEqual(self.m.verified, {T, OTHER})

    async def test_no_silent_retirement_on_missing_null_rpc_or_malformed_middle_page(self):
        m, native = self.m, self.native
        await m.scan()
        m.event(approval(), 1)
        key = next(iter(m.states[T].pending))
        for pages in (native.loaded, native.catalog):
            original = pages.copy()
            for page in ({}, {"data": None}, {"data": [None]}, {"data": [], "nextCursor": "page"}):
                pages.update({None: {"data": [], "nextCursor": "page"}, "page": page})
                with self.subTest(page=page), self.assertRaises(ConnectionError):
                    await m.scan()
                self.assertIn(key, m.states[T].pending)
                self.assertFalse(m.verified)
                self.assertTrue(m.states[T].facts().pending_uncertain)
                pages.clear()
                pages.update(original)
                await m.scan()
                self.assertIn(key, m.require(T).pending)
        self.assertEqual(native.attached, [T, OTHER])
        native.catalog[None] = {"data": []}
        await m.scan()
        self.assertFalse(m.verified or m.states)

    async def test_unreadable_thread_is_quarantined_without_disabling_its_peer(self):
        m, native = self.m, self.native
        await m.scan()
        m.event(approval(), 1)
        for value in (
            {},
            {"thread": None},
            {"thread": metadata(OTHER)},
            {"thread": metadata(status={"type": 4})},
            {"thread": dict(metadata(), forkedFromId=["unknown"])},
            RpcError(-1, "private"),
        ):
            with self.subTest(value=value):
                native.read[T] = value
                result = await m.scan()
                self.assertEqual(result["unreadable"], 1)
                self.assertEqual(m.verified, {OTHER})
                self.assertTrue(m.require(OTHER).attached)
                self.assertEqual(len(m.states[T].pending), 1)
                with self.assertRaises(KeyError):
                    m.require(T)
                native.read[T] = {"thread": metadata()}
                await m.scan()
                self.assertEqual(len(m.require(T).pending), 1)
                self.assertFalse(m.require(T).facts().pending_uncertain)
        self.assertEqual(native.attached, [T, OTHER])

    async def test_expired_stale_hint_cannot_authorize_or_revive_a_request(self):
        m, native = self.m, self.native
        await m.scan()
        m.event(approval(), 1)
        native.read[T] = RpcError(-1, "private")
        with patch("codex_rc.sessions.STALE_HINT_SECONDS", 0.01, create=True):
            await m.scan()
            await asyncio.sleep(0.05)
            self.assertNotIn(T, m.states)
        native.read[T] = {"thread": metadata()}
        await m.scan()
        self.assertFalse(m.require(T).pending)
        self.assertEqual(native.attached, [T, OTHER, T])

    async def test_stale_clock_without_new_scan_does_not_count_as_rpc_failure(self):
        m = self.m
        with patch("codex_rc.sessions.SCAN_FRESH_SECONDS", 0.01):
            await m.scan()
            previous = m.scan_health.last_success
            self.assertIsNotNone(previous)
            await asyncio.sleep(0.04)
        self.assertTrue(m.scan_health.stale)
        self.assertEqual(m.scan_health.failures, 0)
        self.assertEqual(m.scan_health.error, "expired")
        self.assertFalse(m.verified)
        await m.scan()
        self.assertGreater(m.scan_health.last_success, previous)
        self.assertFalse(m.scan_health.stale)
        self.assertEqual(self.native.attached, [T, OTHER])

    async def test_close_and_create_during_scan_do_not_resurrect_or_lose_threads(self):
        m, native = self.m, self.native
        native.pause = asyncio.Event()
        task = asyncio.create_task(m.scan())
        await asyncio.wait_for(native.reading.wait(), 1)
        m.event({"method": "thread/closed", "params": {"threadId": T}}, 3)
        fresh = m.states["new"] = ThreadState("new", metadata("new"), attached=True)
        m.verified.add("new")
        m.created_here.add("new")
        native.pause.set()
        await task
        self.assertIs(m.require("new"), fresh)
        self.assertTrue(m.current_created("new"))
        self.assertEqual(m.verified, {OTHER, "new"})
        self.assertEqual(native.attached, [OTHER])

    async def test_account_change_discards_staged_snapshot_and_old_events(self):
        m, native = self.m, self.native
        native.pause = asyncio.Event()
        task = asyncio.create_task(m.scan())
        await asyncio.wait_for(native.reading.wait(), 1)
        m.event({"method": "account/updated", "params": {}}, 3)
        native.pause.set()
        with self.assertRaises(Conflict):
            await task
        self.assertFalse(m.states or m.synchronized or m.verified or native.attached)

    async def test_allowlist_ephemeral_and_subagents_are_not_attached(self):
        self.m.allowlist = frozenset({T})
        self.native.catalog[None] = {"data": [metadata()]}
        self.native.read[T] = {"thread": dict(metadata(), ephemeral=True)}
        await self.m.scan()
        self.assertFalse(self.m.verified or self.native.attached)
        self.native.read[T] = {"thread": dict(metadata(), parentThreadId="parent")}
        await self.m.scan()
        self.assertFalse(self.m.verified or self.native.attached)

    async def test_materialized_created_thread_obeys_next_account_removal(self):
        m, native = self.m, self.native
        m.created_here.add(T)
        m.verified.add(T)
        m.states[T] = ThreadState(T, metadata(), attached=True)
        await m.scan()
        self.assertNotIn(T, m.created_here)
        native.catalog[None] = {"data": [metadata(OTHER)]}
        await m.scan()
        self.assertNotIn(T, m.verified)
        self.assertNotIn(T, m.states)
        self.assertEqual(native.attached, [OTHER])

    async def test_request_updates_keep_key_and_only_matching_resolution_finishes_once(self):
        m = self.m
        await m.scan()
        m.event(approval(), 1)
        state = m.require(T)
        (key,) = state.pending
        update = approval()
        update["params"].update(command="printf updated", availableDecisions=["cancel"])
        m.event(update, 2)
        self.assertEqual(state.public_pending()[0]["command"], "printf updated")
        self.assertEqual(state.public_pending()[0]["options"], ["cancel"])
        self.assertEqual(list(state.pending), [key])
        m.event(approval(), 1)
        self.assertEqual(state.public_pending()[0]["command"], "printf updated")
        m.event({"method": "serverRequest/resolved", "params": {"threadId": OTHER, "requestId": 7}}, 3)
        m.event({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": "7"}}, 4)
        with self.assertRaises(Conflict):
            state.pending[key].response("decline", None)
        state.pending[key].submitted = True
        state.pending[key].operation_id = "operation"
        m.on_resolved = Mock()
        m.event(resolved(), 5)
        m.event(resolved(), 6)
        m.event(update, 2)
        m.on_resolved.assert_called_once_with("operation")
        self.assertFalse(state.pending)

    async def test_stale_or_incomplete_approval_cannot_reuse_old_context(self):
        m = self.m
        await m.scan()
        m.event(approval(), 1)
        (key,) = m.require(T).pending
        m.event({"id": 7, "method": approval()["method"], "params": {"threadId": T}}, 2)
        self.assertTrue(m.require(T).pending[key].public()["contextIncomplete"])
        m.event(approval(), 3)
        request = m.require(T).pending[key]
        request.submitted = True
        request.operation_id = "obsolete"
        m.on_resolved = Mock()
        update = approval()
        update["params"]["command"] = "printf changed"
        m.event(update, 4)
        self.assertTrue(m.require(T).pending[key].submitted)
        m.event(resolved(), 5)
        m.on_resolved.assert_not_called()

    async def test_file_context_digest_covers_original_changes_and_is_not_published(self):
        m = self.m
        await m.scan()
        m.event(
            {
                "id": 7,
                "method": "item/fileChange/requestApproval",
                "params": {"threadId": T, "turnId": "turn", "itemId": "file"},
            },
            1,
        )
        state = m.require(T)
        (request,) = state.pending.values()

        def file_change(diff, extra="first"):
            return {
                "type": "fileChange",
                "id": "file",
                "changes": [{"path": "file", "kind": {"type": "update"}, "diff": diff, "extra": extra}],
            }

        state.remember_approval_item("turn", file_change("same"))
        first = request.item_context["sourceDigest"]
        self.assertNotIn("sourceDigest", request.public())
        request.operation_id = "obsolete"
        request.submitted = True
        state.remember_approval_item("turn", file_change("same", "second"))
        self.assertNotEqual(request.item_context["sourceDigest"], first)
        self.assertIsNone(request.operation_id)
        self.assertTrue(request.submitted)
        m.on_resolved = Mock()
        m.event(resolved(), 2)
        m.on_resolved.assert_not_called()
        large = approval_item(file_change("a" * APPROVAL_CONTEXT_BYTES))
        larger = approval_item(file_change("b" * APPROVAL_CONTEXT_BYTES))
        self.assertTrue(large["oversize"])
        self.assertNotEqual(large["sourceDigest"], larger["sourceDigest"])

    async def test_same_async_question_key_cannot_reuse_old_options(self):
        m = self.m
        await m.scan()
        state = m.require(T)
        item = {
            "type": "agentMessage",
            "id": "question",
            "delivery": "async",
            "questions": [{"title": "Choose", "options": ["A", "B"]}],
        }
        state.remember_async_item(item)
        (key,) = state.async_pending
        old = state.async_pending[key]
        state.remember_async_item(dict(item, questions=[{"title": "Choose", "options": ["C", "D"]}]))
        self.assertIsNot(state.async_pending[key], old)
        self.assertEqual(state.public_pending()[0]["questions"][0]["options"][0]["label"], "C")
