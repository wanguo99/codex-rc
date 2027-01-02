"""Exercise the synthetic native event to Web notification boundary entirely in memory."""

import asyncio
from collections import Counter
from contextlib import nullcontext
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from codex_rc.server import notifications
from codex_rc.sessions import QUESTION, SessionManager, ThreadState
from test_async_questions import question
from test_sessions import APPROVAL, OTHER, T, metadata


class NoticeRouting(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        manager = self.manager = SessionManager()
        manager.synchronized = True
        manager.verified.add(T)
        manager.states[T] = ThreadState(T, metadata(), attached=True)
        self.owner = SimpleNamespace(user_id="sample", workspace_id="ws", device_id="browser")
        self.entry = SimpleNamespace(
            target="east",
            manager=manager,
            owner=self.owner,
            online=True,
            rpc=SimpleNamespace(closed=asyncio.Event()),
            usage=SimpleNamespace(account_identity=AsyncMock()),
        )
        db = SimpleNamespace(execute=Mock(return_value=[("browser",)]))
        connections = SimpleNamespace(
            registry=SimpleNamespace(repo=SimpleNamespace(db=lambda: nullcontext(db))),
            active={"east": self.entry},
            permitted=Mock(),
            observations=Counter(),
        )
        self.service = notifications.Notifications(
            connections, SimpleNamespace(database=None, session_key=bytes(32), origins=set())
        )
        manager.on_notice = lambda *args: self.service.enqueue(self.entry, *args)
        self.clock = 0
        clock = patch.object(notifications, "monotonic", side_effect=lambda: self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        block = patch.object(notifications, "post", side_effect=AssertionError("Unexpected network call"))
        block.start()
        self.addCleanup(block.stop)

    def emit(self, method, ref=None, thread=T, **payload):
        event = {"method": method, "params": {"threadId": thread, **payload}}
        if ref is not None:
            event["id"] = ref
        self.manager.event(event, self.manager.last_seq + 1)

    def notices(self):
        result = []
        while not self.service.queue.empty():
            result.append(self.service.queue.get_nowait()[1][2:])
        return result

    def test_prompt_kinds(self):
        self.emit(APPROVAL, 1, itemId="sample")
        self.emit(QUESTION, 2, questions=[{"id": "prompt", "question": "Example"}])
        first, second = self.manager.require(T).pending.values()
        self.assertEqual(self.notices(), [(T, "approval", first.key), (T, "question", second.key)])
        self.assertEqual(notifications.MESSAGES["approval"], "有工具或操作等待审批")
        self.assertEqual(notifications.MESSAGES["question"], "有问题等待回答")

    def test_verified_child_approval_only(self):
        self.emit(APPROVAL, 1, OTHER)
        self.assertEqual(self.notices(), [])
        self.manager.child_approvals.reconcile(
            self.manager,
            SimpleNamespace(spawn_parents={OTHER: T}, threads={T}, waiting_children=set()),
            self.manager.last_seq,
        )
        self.emit(QUESTION, 2, OTHER)
        self.emit(APPROVAL, 3, OTHER)
        (pending,) = self.manager.require(T).pending.values()
        self.assertEqual(pending.approval_path, (OTHER, T))
        self.assertEqual(self.notices(), [(T, "approval", pending.key)])
        self.assertNotIn(OTHER, self.manager.states)

    def test_async_item(self):
        self.emit("item/completed", turnId="turn", item=question("item"))
        (pending,) = self.manager.require(T).async_pending.values()
        self.assertEqual(pending.item_id, "item")
        self.assertEqual(self.notices(), [(T, "question", pending.key)])
        self.emit(
            "item/completed", turnId="turn", item={"type": "agentMessage", "id": "other", "text": "Example"}
        )
        self.assertEqual(self.notices(), [])

    def test_completion_status(self):
        for status in ["completed", "failed", "interrupted", "inProgress"]:
            self.emit("turn/completed", turn={"id": status, "status": status, "items": []})
        self.assertEqual(self.notices(), [(T, "complete", "completed"), (T, "failure", "failed")])
        self.assertEqual(notifications.MESSAGES["complete"], "任务已完成")
        self.assertEqual(notifications.MESSAGES["failure"], "任务执行异常")

    def test_scoped_queue_and_eviction(self):
        def push(ident, thread=T, kind="complete"):
            self.service.enqueue(self.entry, thread, kind, ident)

        for bad in [None, "", "x" * 257, 3]:
            push(bad)
        self.assertTrue(self.service.queue.empty())
        push("a")
        push("a")
        push("a", OTHER)
        push("a", T, "failure")
        self.entry.target = "west"
        push("a")
        self.manager.epoch = "next"
        push("a")
        self.assertEqual(len(self.notices()), 5)
        for n in range(129):
            push(str(n))
        self.assertEqual(len(self.notices()), 128)
        push("128")
        self.assertEqual(self.notices(), [(T, "complete", "128")])
        for n in range(129, 2049):
            push(str(n))
            self.service.queue.get_nowait()
        self.assertEqual(len(self.service.seen), 2048)
        push("0")
        push("2048")
        self.assertEqual(self.notices(), [(T, "complete", "0")])

    def test_visibility_expiry_and_parallel_tabs(self):
        service = self.service
        service.visibility("first", self.owner, True)
        self.assertTrue(service.foreground("sample", "browser"))
        self.assertFalse(service.foreground("other", "browser"))
        self.assertFalse(service.foreground("sample", "other"))
        self.clock = 40
        service.visibility("second", self.owner, True)
        service.visibility("first", self.owner, False)
        self.clock = 84.99
        self.assertTrue(service.foreground("sample", "browser"))
        self.clock = 85
        self.assertFalse(service.foreground("sample", "browser"))

    async def test_delivery_age_and_visibility(self):
        service = self.service
        send = AsyncMock()
        with (
            patch.object(notifications, "account_appearance", return_value=SimpleNamespace(settings=None)),
            patch.object(service, "load", return_value={"local": True}),
            patch.object(service, "send", send),
        ):
            for n in range(3):
                service.enqueue(self.entry, T, "complete", str(n))
            service.visibility("tab", self.owner, True)
            await service.deliver(*service.queue.get_nowait())
            send.assert_not_awaited()
            self.clock = 60
            await service.deliver(*service.queue.get_nowait())
            send.assert_awaited_once()
            self.assertEqual(send.await_args.args[4], "complete")
            recheck = send.await_args.args[-1]
            self.assertTrue(await recheck())
            self.clock = 60.01
            self.assertFalse(await recheck())
            await service.deliver(*service.queue.get_nowait())
            send.assert_awaited_once()
            self.entry.usage.account_identity.assert_awaited_once_with(fresh=True, allow_accountless=True)

    async def test_no_conversation_in_notification_payload(self):
        service = self.service
        subscription = SimpleNamespace(endpoint="https://example.invalid/push")
        seen = []

        def capture(_, sub, payload):
            self.assertIs(sub, subscription)
            seen.append(payload)
            return {}, b"example"

        with (
            patch.object(service, "current", return_value=True),
            patch.object(service, "key", return_value=None),
            patch.object(notifications.PushSubscription, "model_validate", return_value=subscription),
            patch.object(notifications, "web_request", side_effect=capture),
            patch.object(notifications, "post", return_value=201) as sent,
        ):
            for kind in ["approval", "question", "complete", "failure"]:
                result = await service.send(
                    "sample", "browser", {"subscription": {"fixture": True}}, "test-link", kind
                )
                self.assertEqual(result, "web")
                self.assertEqual(
                    seen[-1],
                    {"device": "browser", "ticket": "test-link", "body": notifications.MESSAGES[kind]},
                )
        self.assertEqual(sent.call_count, 4)
