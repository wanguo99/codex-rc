import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from codex_rc.sessions import SessionManager, ThreadState, Conflict
from codex_rc.auth import Auth
from codex_rc.queue import NativeQueue
from codex_rc.notifications import Push, Subscription, valid_endpoint
from codex_rc.domain import display_item


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.m = SessionManager(Path("/unused"))
        self.m.connected = self.m.synchronized = True
        self.m.states["thread"] = ThreadState(
            "thread", {"id": "thread", "status": {"type": "idle"}}, attached=True
        )
        self.m.rpc = AsyncMock()
        self.calls = []

        async def call(method, params):
            self.calls.append((method, params))
            if method == "thread/queue/list":
                return {
                    "data": [
                        {"id": "first", "input": [{"type": "text", "text": "fixture"}]},
                        {"id": "second", "input": [{"type": "image"}]},
                    ]
                }
            if method == "thread/read":
                return {"thread": {"id": "thread", "status": {"type": "active"}}}
            return {}

        self.m.rpc.call.side_effect = call
        self.q = NativeQueue(self.m)

    async def test_queue_event_during_send_lock_rejects_before_delivery(self):
        existing = self.m.rpc.call.side_effect
        delivered = []

        async def call(method, params, *, before_send=None):
            if method != "thread/queue/add":
                return await existing(method, params)
            self.m.event({"method": "thread/queue/changed", "params": {"threadId": "thread"}}, 1)
            before_send()
            delivered.append(params)
            return {}

        self.m.rpc.call.side_effect = call
        snapshot = (await self.q.list("thread"))["snapshot"]
        with self.assertRaises(Conflict):
            await self.q.change(
                "thread",
                "add",
                "fixture",
                text="fixture",
                expected_snapshot=snapshot,
                before_send=lambda: None,
            )
        self.assertEqual(delivered, [])

    async def test_native_queue_and_safe_edit(self):
        page = await self.q.list("thread")
        self.assertTrue(page["available"])
        self.assertFalse(page["items"][1]["editable"])
        await self.q.change("thread", "add", "op-stable", text="fixture")
        self.assertEqual(
            self.calls[-1],
            (
                "thread/queue/add",
                {
                    "threadId": "thread",
                    "input": [{"type": "text", "text": "fixture"}],
                    "clientUserMessageId": "op-stable",
                },
            ),
        )
        with self.assertRaises(Conflict):
            await self.q.change("thread", "update", "op", item_id="second", text="changed")
        with self.assertRaises(Conflict):
            await self.q.change("thread", "reorder", "op", order=["first"])
        with self.assertRaises(Conflict):
            await self.q.change("thread", "start", "op", item_id="first")
        await self.q.change("thread", "reorder", "op", order=["second", "first"])
        self.assertEqual(self.calls[-1][0], "thread/queue/reorder")
        self.assertFalse(any(m == "turn/start" for m, _ in self.calls))

    async def test_stale_queue_snapshot_rejects_before_native_mutation(self):
        prior = await self.q.list("thread")
        self.assertEqual(len(prior["snapshot"]), 32)
        with self.assertRaises(Conflict):
            await self.q.change(
                "thread", "reorder", "op", order=["second", "first"], expected_snapshot="0" * 32
            )
        self.assertFalse(any(method == "thread/queue/reorder" for method, _ in self.calls))
        await self.q.change(
            "thread", "reorder", "op", order=["second", "first"], expected_snapshot=prior["snapshot"]
        )
        self.assertEqual(self.calls[-1][0], "thread/queue/reorder")

    async def test_full_content_is_scoped_and_chunked(self):
        full = "x" * 40000
        self.assertTrue(display_item({"id": "item", "type": "agentMessage", "text": full})["truncatedText"])
        self.m.rpc.call.side_effect = None
        self.m.rpc.call.return_value = {
            "data": [{"turnId": "turn", "item": {"id": "item", "type": "agentMessage", "text": full}}]
        }
        data = await self.m.item_content("thread", "turn", "item", "text", 0)
        self.assertEqual(len(data["text"]), 30000)
        self.assertEqual(data["nextOffset"], 30000)
        with self.assertRaises(KeyError):
            await self.m.item_content("other", "turn", "item", "text", 0)


class PushTests(unittest.IsolatedAsyncioTestCase):
    async def test_opt_in_key_and_revocation_no_network(self):
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import serialization

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "db"
            auth = Auth("fixture-password-only", path)
            m = SessionManager(Path("/unused"))
            ident = auth.identity(auth.login("fixture-password-only", True))
            disabled = Push(auth, m)
            self.assertFalse(disabled.status(ident)["available"])
            push = Push(auth, m, "mailto:fixture@example.invalid")
            self.assertTrue(push.status(ident)["available"])
            pub = (
                ec.generate_private_key(ec.SECP256R1())
                .public_key()
                .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            )
            encode = lambda x: base64.urlsafe_b64encode(x).decode().rstrip("=")
            sub = Subscription.model_validate(
                {
                    "endpoint": "https://fcm.googleapis.com/fcm/send/fixture",
                    "keys": {"p256dh": encode(pub), "auth": encode(bytes(range(16)))},
                }
            )
            push.subscribe(ident, sub)
            self.assertTrue(push.status(ident)["subscribed"])
            with patch.object(push, "send", return_value=None) as send:
                await push.notify("attention", "fixture")
                send.assert_called_once()
                auth.revoke(ident.device_id)
                await push.notify("attention", "fixture")
                self.assertEqual(send.call_count, 1)
            restarted = Push(Auth("fixture-password-only", path), m, "mailto:fixture@example.invalid")
            self.assertEqual(push.public_key, restarted.public_key)

    def test_endpoint_allowlist(self):
        self.assertTrue(valid_endpoint("https://fcm.googleapis.com/fcm/send/fixture"))
        self.assertFalse(valid_endpoint("https://localhost/internal"))
        self.assertFalse(valid_endpoint("http://fcm.googleapis.com/fixture"))
        self.assertFalse(valid_endpoint("https://fcm.googleapis.com.example.invalid/fixture"))
