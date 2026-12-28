"""W24-393..408 synthetic native event → queue → device delivery.

Run from the repository root with PYTHONPATH=backend:tests:docs/web-feature-inventory/tests
.venv/bin/python -B scripts/frontend_acceptance/notice_delivery.py.
The inventory fixture blocks network I/O. Both provider calls below are mocks.
"""

import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from codex_rc.server import notifications
from codex_rc.server.appearance import PersonalSettings, PopupException
from codex_rc.sessions import QUESTION
from proof_notices import NoticeRouting
from test_async_questions import question
from test_sessions import APPROVAL, OTHER, T


class Delivery(NoticeRouting):
    def setUp(self):
        super().setUp()
        self.profile = PersonalSettings(
            theme="dark",
            chatWidth=90,
            statusFields=[],
            renderAllMessages=False,
            autoInteractionPopup=True,
            terminalPasteEnter=True,
            confirmSystemPaste=True,
        )
        self.origin = "https://fixture.invalid"
        self.service.config.origins.add(self.origin)
        self.web = self.origin + "/push"
        self.device = {"subscription": {"fixture": True}, "barkKey": "fixture-only", "origin": self.origin}
        self.service.repo.active_device = Mock(return_value=True)
        self.enterContext(patch.object(self.service, "load", return_value=self.device))
        self.enterContext(patch.object(self.service, "key", return_value=None))
        self.enterContext(
            patch.object(
                notifications, "account_appearance", return_value=SimpleNamespace(settings=self.profile)
            )
        )
        self.enterContext(
            patch.object(
                notifications.PushSubscription,
                "model_validate",
                return_value=SimpleNamespace(endpoint=self.web),
            )
        )
        self.prepare = self.enterContext(
            patch.object(notifications, "web_request", return_value=({}, b"fixture"))
        )
        self.post = self.enterContext(patch.object(notifications, "post", return_value=201))

    def turn(self, status, identifier):
        self.emit("turn/completed", turn={"status": status, "id": identifier, "items": []})

    async def deliver(self):
        created, key = self.service.queue.get_nowait()
        await self.service.deliver(created, key)
        return key

    async def routed(self, expected):
        key = await self.deliver()
        self.assertTrue(self.service.queue.empty())
        self.assertEqual(key, ("east", self.manager.epoch, T, *expected))
        self.post.assert_called_once_with(self.web, {}, b"fixture")
        (ticket,) = self.service.links
        self.assertRegex(ticket, r"^[a-zA-Z0-9_-]{32}$")
        self.assertEqual(self.service.links[ticket][2:], ("browser", key))
        payload = self.prepare.call_args.args[2]
        self.assertEqual(set(payload), {"body", "ticket", "device"})
        self.assertEqual((payload["ticket"], payload["device"]), (ticket, "browser"))
        return payload["body"]

    async def test_393_approval(self):
        self.emit(APPROVAL, 11, itemId="sample")
        (pending,) = self.manager.require(T).pending.values()
        self.assertEqual(pending.request_id, 11)
        self.assertEqual(await self.routed(("approval", pending.key)), "有工具或操作等待审批", "W24-393")

    async def test_394_child(self):
        self.emit(APPROVAL, 12, OTHER)
        self.assertTrue(self.service.queue.empty())
        self.manager.child_approvals.reconcile(
            self.manager,
            SimpleNamespace(spawn_parents={OTHER: T}, threads={T}, waiting_children=set()),
            self.manager.last_seq,
        )
        self.emit(APPROVAL, 13, OTHER)
        (pending,) = self.manager.require(T).pending.values()
        self.assertEqual((pending.request_id, pending.approval_path), (13, (OTHER, T)))
        self.assertEqual(await self.routed(("approval", pending.key)), "有工具或操作等待审批", "W24-394")

    async def test_395_question(self):
        self.emit(QUESTION, 14, questions=[{"id": "sample", "question": "fixture"}])
        (pending,) = self.manager.require(T).pending.values()
        self.assertEqual(pending.request_id, 14)
        self.assertEqual(await self.routed(("question", pending.key)), "有问题等待回答", "W24-395")

    async def test_396_async_item(self):
        self.emit("item/completed", turnId="turn", item=question("async-item"))
        (pending,) = self.manager.require(T).async_pending.values()
        self.assertEqual(pending.item_id, "async-item")
        self.assertEqual(await self.routed(("question", pending.key)), "有问题等待回答", "W24-396")

    async def test_397_complete(self):
        self.turn("interrupted", "not-complete")
        self.turn("completed", "done")
        self.assertEqual(await self.routed(("complete", "done")), "任务已完成", "W24-397")

    async def test_398_failure(self):
        self.turn("inProgress", "not-failed")
        self.turn("failed", "failed")
        self.assertEqual(await self.routed(("failure", "failed")), "任务执行异常", "W24-398")

    async def test_399_scoped_deduplication(self):
        def enqueue(identifier, thread=T, kind="complete"):
            self.service.enqueue(self.entry, thread, kind, identifier)

        enqueue("same")
        enqueue("same")
        await self.deliver()
        enqueue("same")
        self.assertTrue(self.service.queue.empty())
        enqueue("same", OTHER)
        enqueue("same", kind="failure")
        self.entry.target = "other"
        enqueue("same")
        self.manager.epoch = "other"
        enqueue("same")
        self.assertEqual(len(self.notices()), 4)
        for i in range(129):
            enqueue(str(i))
        self.assertEqual(len(self.notices()), 128)
        for i in range(128, 2049):
            enqueue(str(i))
            self.service.queue.get_nowait()
        enqueue("2048")
        enqueue("0")
        self.assertEqual(
            (self.post.call_count, len(self.service.seen), self.notices()),
            (1, 2048, [(T, "complete", "0")]),
            "W24-399",
        )

    async def test_400_age(self):
        self.turn("completed", "on-time")
        self.turn("completed", "late")
        self.clock = 60
        await self.deliver()
        self.assertEqual(self.post.call_count, 1)
        self.clock = 60.01
        await self.deliver()
        self.assertEqual(
            (self.post.call_count, self.entry.usage.account_identity.await_count), (1, 1), "W24-400"
        )

    async def test_401_resolved(self):
        self.emit(APPROVAL, 15, itemId="item")
        self.emit(QUESTION, 16, questions=[{"id": "sample", "question": "fixture"}])
        self.emit("item/completed", turnId="turn", item=question("async"))
        state = self.manager.require(T)
        approval, question_card = state.pending.values()
        approval.submitted = True
        del state.pending[question_card.key]
        state.async_pending.clear()
        for _ in range(3):
            key = await self.deliver()
            self.assertFalse(notifications.interaction_current(self.entry, *key[2:]))
        self.assertEqual((self.post.call_count, len(self.service.links)), (0, 0), "W24-401")

    async def test_402_foreground(self):
        self.service.visibility("first", self.owner, True)
        self.clock = 20
        self.service.visibility("second", self.owner, True)
        self.service.visibility("first", self.owner, False)
        self.clock = 64.99
        self.turn("completed", "visible")
        await self.deliver()
        self.post.assert_not_called()
        self.clock = 65
        self.turn("completed", "expired")
        await self.deliver()
        self.assertEqual((self.post.call_count, len(self.service.links)), (1, 1), "W24-402")

    async def all_kinds(self, offset):
        start = self.prepare.call_count
        self.emit(APPROVAL, offset, itemId=str(offset))
        self.emit(QUESTION, offset + 1, questions=[{"id": "sample", "question": "fixture"}])
        self.turn("completed", "complete-" + str(offset))
        self.turn("failed", "failure-" + str(offset))
        for _ in range(4):
            await self.deliver()
        return [item.args[2]["body"] for item in self.prepare.call_args_list[start:]]

    async def test_403_disabled_kind(self):
        for i, kind in enumerate(["approval", "question", "complete", "failure"]):
            self.profile.notifications = [kind]
            self.assertEqual(await self.all_kinds(100 + i * 2), [notifications.MESSAGES[kind]], "W24-403")

    async def test_404_scope(self):
        self.profile.autoInteractionPopup = False
        self.profile.pushFollowsPopup = True
        self.assertEqual(await self.all_kinds(110), [], "W24-404")
        self.profile.pushFollowsPopup = False
        self.assertEqual(len(await self.all_kinds(112)), 4)

    async def test_405_mute(self):
        self.profile.mutedSessions = [PopupException(target="east", threadId=T)]
        for i, follow in enumerate([True, False]):
            self.profile.pushFollowsPopup = follow
            self.assertEqual(await self.all_kinds(120 + i * 2), [], "W24-405")
        self.profile.mutedSessions.clear()
        self.assertEqual(len(await self.all_kinds(124)), 4)

    async def test_406_toggle(self):
        self.turn("completed", "sent")
        await self.deliver()
        (old,) = self.service.links
        self.turn("completed", "queued-before")
        self.service.mutes_changed(self.owner, {("east", T)})
        self.assertNotIn(old, self.service.links)
        self.turn("completed", "queued-during")
        self.service.mutes_changed(self.owner, {("east", T)})
        await self.deliver()
        await self.deliver()
        self.assertEqual((self.post.call_count, len(self.service.links)), (1, 0), "W24-406")
        self.turn("completed", "new")
        await self.deliver()
        self.assertEqual(self.post.call_count, 2)

    async def test_407_primary(self):
        self.turn("completed", "first")
        await self.deliver()
        self.service.repo.active_device.assert_called_once_with("sample", "browser")
        self.service.repo.active_device.return_value = False
        self.turn("failed", "revoked")
        await self.deliver()
        self.assertEqual([call.args[0] for call in self.post.call_args_list], [self.web], "W24-407")

    async def test_408_fallback(self):
        self.post.side_effect = [503, 200, 200]
        self.turn("failed", "fallback")
        await self.deliver()
        (ticket,) = self.service.links
        endpoint = "https://api.day.app/push"
        self.assertEqual([call.args[0] for call in self.post.call_args_list], [self.web, endpoint])
        content = json.loads(self.post.call_args.args[2])
        self.assertEqual(
            content,
            {
                "device_key": "fixture-only",
                "title": "Codex RC",
                "body": "任务执行异常",
                "url": self.origin + "/#notice=" + ticket,
            },
            "W24-408",
        )
        del self.device["subscription"]
        self.device["origin"] = "https://unapproved.invalid"
        self.turn("completed", "unapproved")
        await self.deliver()
        self.assertEqual(self.post.call_args.args[0], endpoint)
        self.assertNotIn("url", json.loads(self.post.call_args.args[2]))


if __name__ == "__main__":
    methods = sorted(name for name in vars(Delivery) if name.startswith("test_"))
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(Delivery(name) for name in methods))
    raise SystemExit(not result.wasSuccessful() or result.testsRun != 16)
