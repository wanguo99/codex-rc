"""Synthetic native patch revisions and account invalidation at the A/B boundary."""

import asyncio
import json
from unittest.mock import AsyncMock, Mock, patch

from central_catalog_fixture import CatalogFixture
from codex_rc.domain import Conflict
from test_commercial_runtime_events import Workspace, until
from test_sessions import T


def changes(diff):
    return [{"path": "sample", "kind": {"type": "update"}, "diff": diff}]


class RuntimeAuthority(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.target = self.ids[0]
        self.base = "/api/v2/targets/" + self.target
        self.entry = self.runtime.active[self.target]
        self.manager = self.entry.manager
        self.wire = self.wires["alpha"]
        await self.manager.scan()
        self.state = self.manager.require(T)
        self.scope = {"threadId": T, "turnId": "turn", "itemId": "file"}

    async def deliver(self, method, params, **fields):
        previous = self.entry.rpc.sequence
        await self.wire.q.put(json.dumps({"method": method, "params": params, **fields}))
        await until(lambda: self.entry.rpc.sequence > previous)

    async def file_request(self, *, context=True):
        if context:
            await self.deliver(
                "item/started",
                {
                    "threadId": T,
                    "turnId": "turn",
                    "item": {"id": "file", "type": "fileChange", "changes": changes("+first")},
                },
            )
        await self.deliver("item/fileChange/requestApproval", {**self.scope, "startedAtMs": 1000}, id=7)
        return next(iter(self.state.pending.values()))

    async def test_patch_updates_exact_pending_item_before_approval_or_final_send(self):
        update = "item/fileChange/patchUpdated"
        await self.deliver(update, {**self.scope, "changes": changes("+first")})
        request = await self.file_request(context=False)
        first = request.item_context["sourceDigest"]
        self.assertIn("+first", request.public()["diff"])
        for other in ({"itemId": "other"}, {"turnId": "other"}):
            await self.deliver(update, {**self.scope, **other, "changes": changes("+other")})
            self.assertEqual(request.item_context["sourceDigest"], first)

        def verify():
            if request.item_context["sourceDigest"] != first:
                raise Conflict("Updated context")

        async with self.entry.rpc.send_lock:
            task = asyncio.create_task(
                self.manager.answer(T, request.key, "accept", None, before_send=verify)
            )
            await until(self.state.lock.locked)
            await self.deliver(update, {**self.scope, "changes": changes("+updated")})
        with self.assertRaises(Conflict):
            await task
        self.assertEqual(request.key, self.state.public_pending()[0]["key"])
        self.assertIn("+updated", request.public()["diff"])
        self.assertFalse(request.submitted or self.wire.responses)

    async def test_malformed_patch_revokes_old_context_even_when_an_old_read_is_available(self):
        req = await self.file_request()
        prior = {"type": "fileChange", "id": "file", "changes": changes("+first")}
        old_read = AsyncMock(return_value={"data": [{"turnId": "turn", "item": prior}]})
        with patch.object(self.entry.rpc, "call", old_read):
            for invalid in (
                None,
                [],
                [None],
                [{"path": "sample", "kind": {"type": ["update"]}, "diff": "+changed"}],
            ):
                for method in ("item/fileChange/patchUpdated", "item/started", "item/completed"):
                    with self.subTest(method=method, invalid=invalid):
                        params = {**self.scope, "changes": invalid}
                        if method != "item/fileChange/patchUpdated":
                            params = {
                                "threadId": T,
                                "turnId": "turn",
                                "item": {**prior, "changes": invalid},
                            }
                        await self.deliver(method, params)
                        await self.manager.recover_approval_contexts(self.state)
                        self.assertTrue(req.public()["contextIncomplete"])
                        self.assertNotIn("diff", req.public())
                        with self.assertRaises(Conflict):
                            await self.manager.answer(T, req.key, "accept", None)
                        await self.deliver(
                            "item/fileChange/patchUpdated", {**self.scope, "changes": changes("+fresh")}
                        )
                        self.assertIn("+fresh", req.public()["diff"])
        old_read.assert_not_called()
        self.assertFalse(self.wire.responses)

    async def test_approval_scope_requires_fresh_attachment(self):
        from dataclasses import replace

        from codex_rc.central.interaction_claims import context_version
        from codex_rc.central.operation_journal import OperationScope

        req = await self.file_request()
        scope = OperationScope("fixture", self.manager.epoch)

        def version(target=self.target, owner=self.entry.owner, current=scope):
            return context_version(b"f" * 32, owner, target, current, self.state, req.public())

        original = version()
        self.assertIsNotNone(original)
        self.assertNotEqual(original, version(target=self.ids[1]))
        self.assertNotEqual(original, version(owner=replace(self.entry.owner, user_id="other")))
        self.assertNotEqual(original, version(current=OperationScope("fixture", "next")))
        self.assertNotEqual(original, version(current=OperationScope("other", scope.epoch)))
        self.state.stale_until = 123
        self.assertFalse(self.state.summary()["attached"])
        self.assertIsNone(version())
        self.assertFalse(self.wire.responses)

    async def test_changed_patch_disallows_confirming_a_previous_response(self):
        req = await self.file_request()
        req.submitted = True
        req.operation_id = "original-operation"
        self.manager.on_resolved = Mock()
        await self.deliver("item/fileChange/patchUpdated", {**self.scope, "changes": changes("+first")})
        self.assertEqual(req.operation_id, "original-operation")
        await self.deliver("item/fileChange/patchUpdated", {**self.scope, "changes": changes("+next")})
        await self.deliver("serverRequest/resolved", {"threadId": T, "requestId": 7})
        self.manager.on_resolved.assert_not_called()
        self.assertFalse(self.state.pending)

    async def test_attachment_does_not_overwrite_an_inflight_patch_with_an_older_page(self):
        original = self.entry.rpc.request

        async def during_attach(method, params, *args, **kwargs):
            if method != "thread/resume":
                return await original(method, params, *args, **kwargs)
            self.state = self.manager.states[T]
            await self.file_request(context=False)
            for diff in ("+initial", "+updated"):
                await self.deliver("item/fileChange/patchUpdated", {**self.scope, "changes": changes(diff)})
            result, barrier = await original(method, params, *args, **kwargs)
            if page_diff:
                item = {"type": "fileChange", "id": "file", "changes": changes(page_diff)}
                result["initialTurnsPage"]["data"] = [{"id": "turn", "items": [item]}]
            return result, barrier

        for page_diff in (None, "+updated", "+older"):
            with self.subTest(page=page_diff):
                self.wire.unloaded.add(T)
                await self.manager.scan()
                self.wire.unloaded.clear()
                with patch.object(self.entry.rpc, "request", during_attach):
                    await self.manager.scan()
                req = next(iter(self.manager.require(T).pending.values()))
                if page_diff == "+older":
                    self.assertTrue(req.public()["contextIncomplete"])
                    with self.assertRaises(Conflict):
                        await self.manager.answer(T, req.key, "accept", None)
                else:
                    self.assertIn("+updated", req.public()["diff"])
        self.assertFalse(self.wire.responses)

    async def test_detected_account_mismatch_without_notification_retires_only_old_generation(self):
        stream = Workspace(self, self.a, True)
        await stream.event()
        await until(lambda: self.entry.scan_task is not None)
        req = await self.file_request()
        before = await self.a.get(self.base + "/pending")
        self.assertIn(req.key, before.text)
        m, epoch = self.manager, self.manager.epoch
        self.assertFalse(m.invalidate_account("another-generation"))
        self.assertIn(T, m.verified)
        self.wire.account_id = "another-synthetic-account"
        self.assertTrue(m.invalidate_account(epoch))
        self.assertFalse(m.invalidate_account(epoch))
        self.assertNotEqual(m.epoch, epoch)
        self.assertFalse(m.connected or m.synchronized or m.states or m.verified or m.created_here)
        self.assertIsNone(m._scan_expiry)
        self.assertIsNone(self.runtime.scan_diagnostics(self.identity, self.target))
        for suffix in ("/pending", "/active-threads", f"/threads/{T}/interactions"):
            response = await self.a.get(self.base + suffix)
            self.assertIn(response.status_code, (409, 503))
            for value in (req.key, "alpha", "+first"):
                self.assertNotIn(value, response.text)
        await stream.event(accept=lambda event: self.target not in event["targets"])
        await until(lambda: self.target not in self.runtime.active)
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertIsNone(self.entry.scan_task)
        self.assertTrue(self.entry.rpc.closed.is_set())
        self.assertFalse(self.wire.responses)
        self.assertIn(self.ids[1], self.runtime.active)
        self.assertTrue(self.runtime.active[self.ids[1]].online)
