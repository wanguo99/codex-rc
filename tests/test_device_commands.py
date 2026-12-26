"""MD3. Two authenticated browser devices and one synthetic native thread."""

import asyncio
from time import time
from unittest.mock import patch

import httpx

from browser_client import COOKIE, AsyncBrowserClient
from plan_fixture import native_settings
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

    async def ordered_message(self, browser, text):
        control = (await browser.get(self.thread + "/control")).json()
        self.assertTrue(control["serialMessages"])
        return self.body(
            text=text,
            expectedTurnId=control["thread"]["activeTurnId"],
            inputVersion=control["inputVersion"],
            followCurrent=True,
        )

    def observe_mode(self, mode):
        self.entry.manager.require(T).apply(
            {
                "method": "thread/settings/updated",
                "params": {"threadId": T, "threadSettings": native_settings(mode)},
            }
        )

    async def test_plan_switch_after_message_preflight_rejects_at_dispatch(self):
        self.observe_mode("plan")
        message = await self.ordered_message(self.a, "discuss only")
        rpc = self.entry.rpc
        send = rpc.send

        async def changed_before_send(frame, *, before_send=None):
            if frame.get("method") == "turn/start":
                self.observe_mode("default")
            await send(frame, before_send=before_send)

        with patch.object(rpc, "send", changed_before_send):
            result = await self.a.post(self.path, json=message)
        self.assertEqual(result.json()["state"], "rejected", result.text)
        self.assertEqual(self.entry.manager.require(T).collaboration.mode, "default")
        self.assertFalse(self.calls("turn/start"))
        self.assertEqual((await self.a.post(self.path, json=message)).json(), result.json())
        fresh = await self.ordered_message(self.a, "execute after review")
        self.assertNotEqual(fresh["inputVersion"], message["inputVersion"])
        self.assertEqual((await self.a.post(self.path, json=fresh)).json()["state"], "confirmed")
        self.assertEqual(len(self.calls("turn/start")), 1)

    async def test_same_mode_settings_notice_does_not_invalidate_message_input(self):
        self.observe_mode("default")
        state = self.entry.manager.require(T)
        old = state.collaboration.revision
        message = await self.ordered_message(self.a, "review")
        self.observe_mode("default")
        self.assertNotEqual(state.collaboration.revision, old)
        self.assertEqual((await self.a.post(self.path, json=message)).json()["state"], "confirmed")

    async def overlapping_messages(self, left, right, *, after_first=None):
        entered, release = asyncio.Event(), asyncio.Event()
        executor = self.app.state.operation_executor
        send = self.entry.manager.send_message

        async def held(*args, **kwargs):
            if not entered.is_set():
                entered.set()
                await release.wait()
                result = await send(*args, **kwargs)
                if after_first:
                    after_first()
                return result
            return await send(*args, **kwargs)

        with patch.object(self.entry.manager, "send_message", held):
            async with asyncio.timeout(5):
                first = asyncio.create_task(self.a.post(self.path, json=left))
                await entered.wait()
                second = asyncio.create_task(self.peer.post(self.path, json=right))
                try:
                    while not any(lane.count == 2 for lane in executor.message_lanes.values()):
                        await asyncio.sleep(0)
                    self.assertFalse(second.done())
                finally:
                    release.set()
                results = await asyncio.gather(first, second)
        self.assertEqual(executor.message_lanes, {})
        return results

    async def test_ordered_messages_follow_the_predecessor_and_preserve_original_receipt(self):
        self.observe_mode("plan")
        left = await self.ordered_message(self.a, "first")
        right = await self.ordered_message(self.peer, "next")
        first, second = await self.overlapping_messages(
            left, right, after_first=lambda: self.observe_mode("plan")
        )
        self.assertEqual(first.json()["state"], "confirmed", first.text)
        self.assertEqual(second.json()["state"], "confirmed", second.text)
        replay = await self.peer.post(self.path, json=right)
        self.assertEqual(replay.json(), second.json())
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertEqual(len(self.calls("turn/steer")), 1)
        self.assertEqual(self.calls("turn/start")[0]["clientUserMessageId"], left["operationId"])
        steer = self.calls("turn/steer")[0]
        self.assertEqual(steer["clientUserMessageId"], right["operationId"])
        self.assertEqual(steer["expectedTurnId"], self.wire.active_turn)
        changed = await self.peer.post(self.path, json={**right, "followCurrent": False})
        self.assertEqual(changed.status_code, 409)

    async def assert_queued_mode_change_rejected(self, *, completed):
        self.observe_mode("plan")
        first = await self.ordered_message(self.a, "outline")
        second = await self.ordered_message(self.peer, "discussion only")

        def changed_while_waiting():
            if completed:
                state = self.entry.manager.require(T)
                state.absorb_turn({"id": self.wire.active_turn, "status": "completed", "items": []})
                self.wire.active_turn = None
                state.metadata["status"] = {"type": "idle"}
            self.observe_mode("default")

        accepted, refused = await self.overlapping_messages(first, second, after_first=changed_while_waiting)
        self.assertEqual(accepted.json()["state"], "confirmed", accepted.text)
        self.assertEqual(refused.json()["state"], "rejected", refused.text)
        self.assertEqual((await self.peer.post(self.path, json=second)).json(), refused.json())
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertFalse(self.calls("turn/steer"))

    async def test_queued_plan_message_cannot_steer_in_default_mode(self):
        await self.assert_queued_mode_change_rejected(completed=False)

    async def test_queued_plan_message_cannot_start_a_default_turn(self):
        await self.assert_queued_mode_change_rejected(completed=True)

    async def test_ordered_message_starts_after_predecessor_finishes(self):
        left = await self.ordered_message(self.a, "first")
        right = await self.ordered_message(self.peer, "next")

        def finish():
            state = self.entry.manager.require(T)
            state.absorb_turn({"id": self.wire.active_turn, "status": "completed", "items": []})
            self.wire.active_turn = None
            state.metadata["status"] = {"type": "idle"}

        first, second = await self.overlapping_messages(left, right, after_first=finish)
        self.assertEqual(first.json()["state"], "confirmed", first.text)
        self.assertEqual(second.json()["state"], "confirmed", second.text)
        self.assertEqual([call["input"][0]["text"] for call in self.calls("turn/start")], ["first", "next"])
        self.assertFalse(self.calls("turn/steer"))

    async def test_ordered_messages_require_device_version_and_reject_an_external_turn(self):
        left = await self.ordered_message(self.a, "first")
        right = await self.ordered_message(self.peer, "next")
        invalid = {**right, "inputVersion": None}
        self.before_dispatch(await self.peer.post(self.path, json=invalid), "INVALID_REQUEST")
        wrong_device = {**right, "inputVersion": left["inputVersion"]}
        _, rejected = await self.overlapping_messages(left, wrong_device)
        self.assertEqual(rejected.json()["state"], "rejected")
        self.assertFalse(self.calls("turn/steer"))
        left = await self.ordered_message(self.a, "first steer")
        right = await self.ordered_message(self.peer, "second steer")

        def external_turn():
            state = self.entry.manager.require(T)
            self.wire.active_turn = "cli-turn"
            state.absorb_turn({"id": "cli-turn", "status": "inProgress", "items": []})

        _, rejected = await self.overlapping_messages(left, right, after_first=external_turn)
        self.assertEqual(rejected.json()["state"], "rejected")
        self.assertEqual(len(self.calls("turn/steer")), 1)

    async def test_ordered_message_never_dispatches_after_an_unknown_predecessor(self):
        left = await self.ordered_message(self.a, "first")
        right = await self.ordered_message(self.peer, "second")
        self.wire.fail_write = True
        first, second = await self.overlapping_messages(left, right)
        self.assertEqual(first.json()["state"], "unknown")
        self.before_dispatch(second, "WRITE_REJECTED", 409)
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertFalse(self.calls("turn/steer"))
