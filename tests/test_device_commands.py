"""MD3. Two authenticated browser devices and one synthetic native thread."""

import asyncio
from time import time
from unittest.mock import patch

import httpx

from browser_client import COOKIE, AsyncBrowserClient
from test_commercial_writes_receipts import WriteFixture
from test_sessions import T


class DeviceCommands(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        token = "fixture-peer-device"
        self.repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        self.peer = AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        )
        self.addAsyncCleanup(self.peer.aclose)
        await self.attach()
        self.path = self.thread + "/messages"

    async def test_concurrent_start_and_replay(self):
        message = self.body(text="shared attempt", expectedTurnId=None)
        results = await asyncio.gather(
            self.a.post(self.path, json=message), self.peer.post(self.path, json=message)
        )
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertEqual(self.calls("turn/start")[0]["clientUserMessageId"], message["operationId"])
        self.assertIn("confirmed", [r.json().get("state") for r in results])
        receipt = await self.peer.get(self.record_path(message))
        self.assertEqual(receipt.json()["state"], "confirmed")
        again = await self.peer.post(self.path, json=message)
        self.assertEqual(again.json(), receipt.json())
        conflict = await self.peer.post(self.path, json={**message, "text": "other payload"})
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertFalse(self.calls("turn/steer"))

    async def test_independent_steers_and_cli_completion(self):
        initial = self.body(text="first", expectedTurnId=None)
        response = await self.a.post(self.path, json=initial)
        self.assertEqual(response.json()["state"], "confirmed")
        turn = self.wire.active_turn
        for left, right in [("same", "same"), ("left", "right")]:
            bodies = [self.body(text=text, expectedTurnId=turn) for text in (left, right)]
            entered, release = asyncio.Event(), asyncio.Event()
            send = self.entry.manager.send_message

            async def held(*args, **kwargs):
                entered.set()
                await release.wait()
                return await send(*args, **kwargs)

            with patch.object(self.entry.manager, "send_message", held):
                first = asyncio.create_task(self.a.post(self.path, json=bodies[0]))
                try:
                    async with asyncio.timeout(5):
                        await entered.wait()
                        blocked = await self.peer.post(self.path, json=bodies[1])
                        self.before_dispatch(blocked, "WRITE_REJECTED", 409)
                        self.assertEqual((await self.peer.get(self.record_path(bodies[1]))).status_code, 404)
                finally:
                    release.set()
                    result = await first
            self.assertEqual(result.json()["state"], "confirmed")
            # A later explicit user decision has its own ID and is not deduplicated by text.
            retry = self.body(text=right, expectedTurnId=turn)
            response = await self.peer.post(self.path, json=retry)
            self.assertEqual(response.json()["state"], "confirmed")
            self.assertEqual(response.json()["operationId"], retry["operationId"])
        self.assertCountEqual(
            [call["input"][0]["text"] for call in self.calls("turn/steer")], ["same", "same", "left", "right"]
        )
        self.wire.active_turn = None
        self.entry.manager.require(T).absorb_turn({"id": turn, "status": "completed", "items": []})
        for suffix, body in [
            ("/messages", self.body(text="late", expectedTurnId=turn)),
            ("/interrupt", self.body(expectedTurnId=turn)),
        ]:
            result = await self.peer.post(self.thread + suffix, json=body)
            self.assertEqual(result.json()["state"], "rejected")
            self.assertEqual((await self.a.get(self.record_path(body))).json()["state"], "rejected")
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertEqual(len(self.calls("turn/steer")), 4)
        self.assertFalse(self.calls("turn/interrupt"))

    async def test_idle_after_fast_turn_rejects_the_old_device_intent(self):
        control = self.thread + "/control"
        old = (await self.peer.get(control)).json()
        initial = self.body(text="short", expectedTurnId=None)
        self.assertEqual((await self.a.post(self.path, json=initial)).json()["state"], "confirmed")
        state = self.entry.manager.require(T)
        before = (await self.peer.get(control)).json()["inputVersion"]
        state.put_item(
            self.wire.active_turn, {"type": "agentMessage", "id": "reply", "text": "synthetic delta"}
        )
        self.assertEqual((await self.peer.get(control)).json()["inputVersion"], before)
        state.absorb_turn({"id": self.wire.active_turn, "status": "completed", "items": []})
        self.wire.active_turn = None
        state.metadata["status"] = {"type": "idle"}
        stale = self.body(text="from earlier idle view", expectedTurnId=None)
        stale["inputVersion"] = old["inputVersion"]
        result = await self.peer.post(self.path, json=stale)
        self.assertEqual(result.json().get("state"), "rejected", result.text)
        self.assertEqual(len(self.calls("turn/start")), 1)
        fresh = (await self.peer.get(control)).json()["inputVersion"]
        self.assertNotEqual(fresh, old["inputVersion"])
        other = self.body(text="different device", expectedTurnId=None, inputVersion=fresh)
        self.assertEqual((await self.a.post(self.path, json=other)).json()["state"], "rejected")
        self.assertEqual(len(self.calls("turn/start")), 1)
        current = self.body(text="fresh", expectedTurnId=None, inputVersion=fresh)
        self.assertEqual((await self.peer.post(self.path, json=current)).json()["state"], "confirmed")
        self.assertEqual(len(self.calls("turn/start")), 2)
