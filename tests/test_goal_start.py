"""Creation and one-shot startup via the real HTTP journal and a synthetic native transport."""

import json
from unittest.mock import patch
from uuid import uuid4

from catalog_fixture import CatalogFixture
from codex_rc.server.goal_start import START_MESSAGE, GoalStart
from plan_fixture import install_plan_wire, native_settings
from test_goal_files import TEXT, GoalFileRpc
from test_plan_proposals import event, turn
from test_sessions import T


class GoalStartTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.manager = self.runtime.active[self.ids[0]].manager
        self.wire = self.wires["alpha"]
        self.wire.queue_items = []
        self.native = install_plan_wire(self, self.wire)
        self.enterContext(patch("codex_rc.server.goal_start.START_DELAY", 0))
        self.base = f"/api/v2/targets/{self.ids[0]}/threads/{T}"
        response = await self.a.post(self.base + "/resume", json=self.body())
        self.assertEqual(response.json()["state"], "confirmed", response.text)
        self.state = self.manager.require(T)
        self.wire.failed_turn = turn("old")
        self.wire.calls.clear()

    def body(self, **values):
        return {"connectionEpoch": self.manager.epoch, "operationId": str(uuid4()), **values}

    def create(self, mode="start", **proof):
        return self.body(
            change="create", objective="Implement the synthetic proposal", creationMode=mode, **proof
        )

    async def submit(self, body, state="confirmed"):
        response = await self.a.patch(self.base + "/goal", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], state, response.text)
        return response.json()

    def calls(self, method):
        return [p for name, p in self.wire.calls if name == method]

    def between(self, fn):
        finish = GoalStart.finish

        async def wrapper(launch, *args):
            fn()
            return await finish(launch, *args)

        self.enterContext(patch.object(GoalStart, "finish", wrapper))

    def long_goal(self):
        self.fs = GoalFileRpc()
        self.manager.rpc.codex_home = self.fs.codex_home

        async def send(raw):
            msg = json.loads(raw)
            method = msg.get("method", "")
            if not method.startswith("fs/"):
                return await self.native.send(raw)
            params = msg["params"]
            self.wire.calls.append((method, params))
            result = self.fs.respond(method, params)
            await self.wire.q.put(json.dumps({"id": msg["id"], "result": result}))

        self.enterContext(patch.object(self.wire, "send", send))
        return {**self.create(), "objective": TEXT, "useAttachment": True}

    async def changed_during_tail_check(self, change):
        original = self.manager.rpc.call
        changed_under_lock = []

        async def call(method, *args, **kwargs):
            result = await original(method, *args, **kwargs)
            if method == "thread/turns/list" and self.wire.goal:
                changed_under_lock.append(self.state.lock.locked())
                change()
            return result

        with patch.object(self.manager.rpc, "call", side_effect=call):
            result = await self.submit(self.create())
        self.assertEqual(changed_under_lock, [True])
        self.assertEqual(result["goalStart"], "skipped")
        self.assertFalse(self.calls("turn/start"))

    async def asyncTearDown(self):
        self.assertFalse(self.calls("turn/steer"))
        self.assertFalse(self.calls("turn/interrupt"))

    async def test_create_paused_is_one_native_write_and_cannot_be_replayed_as_start(self):
        details = await self.a.get(self.base + "/details?section=goal")
        self.assertTrue(details.json()["goal"]["creationModes"])
        command = self.create("paused")
        result = await self.submit(command)
        self.assertNotIn("goalStart", result)
        self.assertEqual(self.calls("thread/goal/set")[0]["status"], "paused")
        conflict = await self.a.patch(self.base + "/goal", json={**command, "creationMode": "start"})
        self.assertEqual(conflict.status_code, 409)
        self.assertFalse(self.calls("turn/start"))
        self.assertEqual(len(self.calls("thread/goal/set")), 1)

    async def test_only_explicit_creation_can_request_start(self):
        for invalid in (
            self.create(None),
            self.create("auto"),
            self.create(True),
            self.body(change="resume", expectedUpdatedAt=10, creationMode="start"),
            self.body(change="edit", expectedUpdatedAt=10, objective="x", creationMode="start"),
        ):
            response = await self.a.patch(self.base + "/goal", json=invalid)
            self.assertEqual(response.status_code, 422, response.text)
        self.assertFalse(self.calls("thread/goal/set"))

    async def test_plan_creation_falls_back_once_only_while_still_idle(self):
        command = self.create(
            expectedModeRevision=self.state.collaboration.revision,
            expectedProposalRevision=self.state.proposals.revision,
        )
        result = await self.submit(command)
        self.assertEqual(result.get("goalStart"), "sent", result)
        self.assertEqual(self.calls("thread/goal/set")[0]["status"], "active")
        again = await self.submit(command)
        self.assertNotIn("goalStart", again)
        self.assertEqual(len(self.calls("thread/goal/set")), 1)
        (message,) = self.calls("turn/start")
        self.assertEqual(message["input"], [{"type": "text", "text": START_MESSAGE}])
        self.assertNotEqual(message["clientUserMessageId"], command["operationId"])
        receipt = await self.a.get(
            f"/api/v2/targets/{self.ids[0]}/operations/" + message["clientUserMessageId"]
        )
        self.assertEqual(receipt.json()["state"], "confirmed")
        self.assertEqual(receipt.json()["action"], "message")
        self.assertNotIn(START_MESSAGE, receipt.text)

    async def test_native_turn_started_and_finished_during_goal_write_is_not_repeated(self):
        def started():
            self.state.apply(event("turn/started", turn=turn("other", status="inProgress")))
            self.state.apply(event("turn/completed", turn=turn("other")))
            self.state.apply(event("thread/status/changed", status={"type": "idle"}))

        self.between(started)
        self.assertEqual((await self.submit(self.create()))["goalStart"], "observed")
        self.assertFalse(self.calls("turn/start"))

    async def test_missing_turn_notification_but_new_native_tail_does_not_send(self):
        self.wire.failed_turn = turn("new")
        self.assertEqual((await self.submit(self.create()))["goalStart"], "skipped")
        self.assertFalse(self.calls("turn/start"))

    async def test_changed_goal_even_without_notification_prevents_start(self):
        self.between(lambda: self.wire.goal.update(objective="replaced"))
        self.assertEqual((await self.submit(self.create()))["goalStart"], "skipped")
        self.assertFalse(self.calls("turn/start"))

    async def test_same_mode_settings_changed_during_wait_do_not_inherit_activation(self):
        # Other clients can change permissions without changing model or effort.
        settings = native_settings("default") | {"activePermissionProfile": "another-profile"}
        self.between(lambda: self.state.apply(event("thread/settings/updated", threadSettings=settings)))
        self.assertEqual((await self.submit(self.create()))["goalStart"], "skipped")
        self.assertFalse(self.calls("turn/start"))

    async def test_goal_paused_during_tail_check_prevents_start(self):
        await self.changed_during_tail_check(lambda: self.wire.goal.update(status="paused"))

    async def test_model_changed_during_tail_check_prevents_start(self):
        await self.changed_during_tail_check(lambda: self.native.native_thread.update(model="other"))

    async def test_native_error_during_tail_check_never_launches_recovery(self):
        await self.changed_during_tail_check(
            lambda: self.native.native_thread.update(status={"type": "systemError"})
        )

    async def test_native_queue_takes_precedence_over_fallback(self):
        self.wire.queue_items = [{"id": "queue1", "input": [{"type": "text", "text": "prior"}]}]
        self.assertEqual((await self.submit(self.create()))["goalStart"], "skipped")
        self.assertEqual(self.calls("thread/queue/list"), [{"threadId": T, "limit": 1}])
        self.assertFalse(self.calls("turn/start"))

    async def test_unverifiable_queue_never_launches(self):
        self.wire.queue_items = None
        self.assertEqual((await self.submit(self.create()))["goalStart"], "skipped")
        self.assertTrue(self.calls("thread/queue/list"))
        self.assertFalse(self.calls("turn/start"))

    async def test_long_goal_is_rechecked_and_replay_does_not_write_or_send_twice(self):
        command = self.long_goal()
        result = await self.submit(command)
        self.assertEqual(result["goalStart"], "sent")
        self.assertNotIn(TEXT, str(result))
        self.assertNotIn(self.fs.codex_home, str(result))
        self.assertNotIn("goalStart", await self.submit(command))
        self.assertEqual(len(self.calls("fs/writeFile")), 1)
        self.assertGreaterEqual(len(self.calls("fs/readFile")), 2)
        self.assertEqual(len(self.calls("thread/goal/set")), 1)
        (message,) = self.calls("turn/start")
        self.assertEqual(message["input"], [{"type": "text", "text": START_MESSAGE}])

    async def test_changed_long_goal_file_blocks_start(self):
        command = self.long_goal()
        self.between(lambda: self.fs.files.update({next(iter(self.fs.files)): b"changed"}))
        self.assertEqual((await self.submit(command))["goalStart"], "skipped")
        self.assertFalse(self.calls("turn/start"))

    async def test_pending_or_uncertain_interaction_prevents_start(self):
        self.between(lambda: setattr(self.state, "pending_uncertain", True))
        self.assertEqual((await self.submit(self.create()))["goalStart"], "skipped")
        self.assertFalse(self.calls("turn/start"))

    async def test_unknown_goal_or_missing_reply_never_sends(self):
        self.native.failure = "thread/goal/set"
        result = await self.submit(self.create(), "unknown")
        self.assertNotIn("goalStart", result)
        self.assertFalse(self.calls("turn/start"))

    async def test_unknown_start_preserves_goal_receipt_and_cannot_submit_again(self):
        self.wire.fail_write = True
        command = self.create()
        self.assertEqual((await self.submit(command))["goalStart"], "unknown")
        await self.submit(command)
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertEqual(len(self.calls("thread/goal/set")), 1)
