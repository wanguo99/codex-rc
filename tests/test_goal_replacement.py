"""An explicit idle-only replacement is one versioned edit, even on an older thread."""

from unittest.mock import patch
from uuid import uuid4

from catalog_fixture import CatalogFixture
from codex_rc.async_questions import AsyncQuestion
from codex_rc.server.controls import GoalBody
from test_plan_proposals import event
from test_sessions import T, metadata


class GoalReplacementTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.manager = self.runtime.active[self.ids[0]].manager
        self.wire = self.wires["alpha"]
        self.wire.queue_items = []
        self.base = f"/api/v2/targets/{self.ids[0]}/threads/{T}"
        response = await self.a.post(self.base + "/resume", json=self.body())
        self.assertEqual(response.json()["state"], "confirmed", response.text)
        self.state = self.manager.require(T)
        goal = await self.goal()
        self.edit = {
            "change": "edit",
            "objective": "Updated objective",
            "replaceIfIdle": True,
            "expectedRevision": goal["revision"],
            "expectedUpdatedAt": goal["updatedAt"],
        }
        self.wire.calls.clear()

    async def asyncTearDown(self):
        self.assertFalse(
            [
                name
                for name, _ in self.wire.calls
                if name.startswith("turn/") or name in ("thread/goal/clear", "thread/settings/update")
            ]
        )

    def body(self, **values):
        return {"connectionEpoch": self.manager.epoch, "operationId": str(uuid4()), **values}

    async def goal(self):
        response = await self.a.get(self.base + "/details?section=goal")
        return response.json()["goal"]["goal"]

    def writes(self):
        return [params for method, params in self.wire.calls if method == "thread/goal/set"]

    async def reject(self):
        response = await self.a.patch(self.base + "/goal", json=self.body(**self.edit))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], "rejected", response.text)
        self.assertFalse(self.writes())

    async def test_only_true_and_a_versioned_edit_are_valid(self):
        for invalid in (
            *({"replaceIfIdle": value} for value in [None, False, 1, "true"]),
            {"expectedRevision": None},
            {"expectedUpdatedAt": None},
            {"change": "pause", "objective": None},
            {"change": "create", "expectedUpdatedAt": None},
        ):
            response = await self.a.patch(self.base + "/goal", json=self.body(**(self.edit | invalid)))
            self.assertEqual(response.status_code, 422, response.text)
        self.assertFalse(self.wire.calls)

    async def test_single_edit_without_verified_mode_replay_and_legacy_fingerprint(self):
        self.assertIsNone(self.state.collaboration.revision)
        body = self.body(**self.edit)
        path = self.base + "/goal"
        response = await self.a.patch(path, json=body)
        self.assertEqual(response.json()["state"], "confirmed", response.text)
        self.assertNotIn("goalStart", response.json())
        self.assertEqual((await self.a.patch(path, json=body)).json(), response.json())
        body.pop("replaceIfIdle")
        self.assertEqual(GoalBody(**body).model_dump(mode="json"), body)
        self.assertEqual((await self.a.patch(path, json=body)).status_code, 409)
        self.assertEqual(
            self.writes(), [{"threadId": T, "origin": "user", "objective": self.edit["objective"]}]
        )
        self.assertIn(("thread/queue/list", {"threadId": T, "limit": 1}), self.wire.calls)
        self.assertIn(("thread/read", {"threadId": T, "includeTurns": False}), self.wire.calls)

    async def test_active_and_matching_goal_required_even_in_the_same_second(self):
        self.wire.goal["objective"] = "another objective"
        await self.reject()
        self.wire.goal["status"] = "paused"
        self.edit["expectedRevision"] = (await self.goal())["revision"]
        await self.reject()

    async def test_local_pending_uncertain_unattached_running_plan_and_queued_inputs_block(self):
        for field, value in [
            ("active_turn", "turn"),
            ("pending_uncertain", True),
            ("waiting_children", {"child"}),
            ("async_pending", {"q": AsyncQuestion("q", "item", {})}),
            ("attached", False),
            ("buffer", []),
        ]:
            with self.subTest(field=field), patch.object(self.state, field, value):
                await self.reject()
        with patch.object(self.state.collaboration, "mode", "plan"):
            await self.reject()
        identity = self.identity
        key = identity.workspace_id, identity.user_id, self.ids[0], self.manager.epoch, T
        with patch.dict(self.app.state.operation_executor.message_lanes, {key: object()}):
            await self.reject()
        self.assertNotIn("thread/goal/get", [name for name, _ in self.wire.calls])

    async def test_native_activity_pending_queue_or_malformed_probe_blocks(self):
        original = self.manager.rpc.call
        for probe, result in [
            ("thread/turns/list", {"data": [{"id": "turn", "status": "inProgress"}]}),
            ("thread/turns/list", {"data": [{}]}),
            ("thread/queue/list", {"data": [{"id": "q"}]}),
            ("thread/queue/list", {"data": [], "nextCursor": "next"}),
            ("thread/queue/list", {}),
            ("thread/read", {"thread": metadata(status={"type": "active"})}),
            (
                "thread/read",
                {"thread": metadata(status={"type": "idle", "activeFlags": ["waitingOnApproval"]})},
            ),
            ("thread/read", {"thread": metadata() | {"canAcceptDirectInput": False}}),
            ("thread/read", {"thread": metadata() | {"collaborationMode": {"mode": "plan"}}}),
        ]:
            with self.subTest(probe=probe, result=result):

                async def call(method, *args, **kwargs):
                    if method == probe:
                        return result
                    return await original(method, *args, **kwargs)

                with patch.object(self.manager.rpc, "call", call):
                    await self.reject()

    async def test_last_dispatch_guard_observes_queue_change_after_native_reads(self):
        original = self.manager.rpc.call
        attempted = []

        async def call(method, *args, **kwargs):
            if method == "thread/goal/set":
                attempted.append(self.state.lock.locked())
                self.manager.event(event("thread/queue/changed"), self.manager.last_seq + 1)
            return await original(method, *args, **kwargs)

        with patch.object(self.manager.rpc, "call", call):
            await self.reject()
        self.assertEqual(attempted, [True])
