"""Isolated task progress, per-child authorisation and explicit Goal changes."""

from unittest.mock import patch
from uuid import uuid4

from catalog_fixture import CatalogFixture
from codex_rc.server.controls import GoalBody
from plan_fixture import native_goal
from test_child_approvals import spawned
from test_plan_proposals import event
from test_sessions import T, OTHER


class TaskProgressTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.manager = self.runtime.active[self.ids[0]].manager
        self.wire = self.wires["alpha"]
        self.base = f"/api/v2/targets/{self.ids[0]}/threads/{T}"
        await self.a.post(self.base + "/resume", json=self.body())

    def body(self, **values):
        return {"connectionEpoch": self.manager.epoch, "operationId": str(uuid4()), **values}

    async def test_details_sections_only_read_requested_data_and_keep_legacy_response(self):
        self.wire.relationships[OTHER] = spawned()
        state = self.manager.require(T)
        state.active_turn = "current"
        steps = [{"step": "Check tests", "status": "inProgress"}]
        state.apply(
            {"method": "turn/plan/updated", "params": {"threadId": T, "turnId": "current", "plan": steps}}
        )
        path = self.base + "/details"
        self.wire.calls.clear()
        response = await self.a.get(path)
        self.assertEqual(response.status_code, 200, response.text)
        legacy = response.json()
        self.assertEqual([method for method, _ in self.wire.calls], ["thread/list", "thread/goal/get"])
        self.assertEqual(legacy["children"]["items"][0]["id"], OTHER)
        self.assertEqual(legacy["goal"]["goal"]["objective"], "fixture goal")
        self.assertEqual(legacy["plan"], {"turnId": "current", "steps": steps})
        self.assertGreater(legacy["planConfirmedAt"], 0)
        calls = {"children": ["thread/list"], "goal": ["thread/goal/get"], "plan": []}
        for section, expected in calls.items():
            with self.subTest(section=section):
                self.wire.calls.clear()
                response = await self.a.get(path, params={"section": section})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual([method for method, _ in self.wire.calls], expected)
                expected_view = legacy | {key: None for key in calls if key != section}
                if section != "plan":
                    expected_view["planConfirmedAt"] = None
                self.assertEqual(response.json(), expected_view)

    async def test_details_sections_enforce_authorization_attachment_and_enum(self):
        path = self.base + "/details"
        self.wire.calls.clear()
        for invalid in ("", "all", "PLAN"):
            self.assertEqual((await self.a.get(path, params={"section": invalid})).status_code, 422)
        self.manager.require(T).attached = False
        for section in ("children", "goal", "plan"):
            query = {"section": section}
            self.assertEqual((await self.b.get(path, params=query)).status_code, 404)
            response = await self.a.get(path, params=query)
            self.assertEqual(response.status_code, 200, response.text)
            for key in ("children", "goal", "plan"):
                self.assertIsNone(response.json()[key])
        self.manager.allowlist = frozenset({OTHER})
        for section in ("children", "goal", "plan"):
            self.assertEqual((await self.a.get(path, params={"section": section})).status_code, 404)
        self.assertEqual(self.wire.calls, [])

    async def test_details_revalidates_thread_permission_after_native_read(self):
        call = self.manager.rpc.call

        async def revoke_after_read(method, params, **kwargs):
            result = await call(method, params, **kwargs)
            if method == "thread/goal/get":
                self.manager.allowlist = frozenset({OTHER})
            return result

        with patch.object(self.manager.rpc, "call", revoke_after_read):
            response = await self.a.get(self.base + "/details", params={"section": "goal"})
        self.assertEqual(response.status_code, 409, response.text)
        self.assertNotIn("fixture goal", response.text)

    async def test_child_page_is_read_only_and_rechecks_parent_account_epoch_and_allowlist(self):
        self.wire.relationships[OTHER] = spawned()
        path = self.base + f"/children/{OTHER}/transcript"
        query = {"epoch": self.manager.epoch}
        self.wire.calls.clear()
        result = await self.a.get(path, params=query)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["threadId"], OTHER)
        self.assertEqual(result.json()["turns"][0]["items"][0]["text"], "alpha")
        self.assertNotIn(OTHER, self.manager.states)
        self.assertFalse(any(m in ("turn/start", "thread/resume") for m, _ in self.wire.calls))
        self.wire.calls.clear()
        self.assertEqual((await self.b.get(path, params=query)).status_code, 404)
        stale = await self.a.get(path, params={"epoch": "old"})
        self.assertEqual(stale.status_code, 409)
        self.assertIn("重新打开「子智能体」", stale.text)
        self.manager.allowlist = frozenset({T})
        self.assertEqual((await self.a.get(path, params=query)).status_code, 404)
        self.manager.allowlist = frozenset()
        self.wire.relationships[OTHER] = dict(spawned(), source="cli")
        self.assertEqual((await self.a.get(path, params=query)).status_code, 404)
        self.assertFalse(any(m in ("thread/items/list", "thread/turns/list") for m, _ in self.wire.calls))

    async def test_only_scoped_current_plan_is_visible(self):
        state = self.manager.require(T)
        state.active_turn = "current"
        steps = [{"step": "Check tests", "status": "inProgress"}]
        for turn in ["stale", "current"]:
            state.apply(
                {"method": "turn/plan/updated", "params": {"threadId": T, "turnId": turn, "plan": steps}}
            )
            data = (await self.a.get(self.base + "/details")).json()
            self.assertEqual(
                data["plan"], {"turnId": "current", "steps": steps} if turn == "current" else None
            )
        state.apply(
            {
                "method": "turn/started",
                "params": {"turn": {"id": "next", "status": "inProgress", "items": []}},
            }
        )
        self.assertIsNone(state.task_plan)

    async def read_goal(self):
        response = await self.a.get(self.base + "/details", params={"section": "goal"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["goal"]["goal"]

    async def test_goal_usage_notice_advances_both_counters_without_changing_the_write_version(self):
        state = self.manager.require(T)
        self.wire.goal = native_goal(tokenBudget=1000)
        original = await self.read_goal()
        self.wire.calls.clear()
        for updated, tokens, seconds in [(10, 25, 0), (10, 25, 4), (11, 36, 5)]:
            with self.subTest(updated=updated, tokens=tokens, seconds=seconds):
                usage = dict(tokensUsed=tokens, timeUsedSeconds=seconds)
                notice = dict(self.wire.goal, updatedAt=updated, **usage)
                state.apply(event("thread/goal/updated", goal=notice))
                self.assertEqual(await self.read_goal(), original | usage)
        self.assertEqual(self.wire.calls, [("thread/goal/get", {"threadId": T})] * 3)

        # A newer authoritative read wins even if its counters are lower.
        self.wire.goal["updatedAt"] = 12
        self.assertEqual(await self.read_goal(), dict(original, updatedAt=12))

    async def test_goal_usage_rejects_other_goals_invalid_samples_and_mixed_counter_pairs(self):
        state = self.manager.require(T)
        self.wire.goal = native_goal(updatedAt=12, tokensUsed=10, timeUsedSeconds=1, tokenBudget=1000)
        original = await self.read_goal()
        notice = dict(self.wire.goal, tokensUsed=30, timeUsedSeconds=5)
        state.apply(event("thread/goal/updated", threadId=OTHER, goal=notice))
        self.assertEqual(await self.read_goal(), original)
        for change in [
            {"threadId": OTHER},
            {"createdAt": 11},
            {"objective": "Another goal"},
            {"status": "paused"},
            {"tokenBudget": 500},
            {"updatedAt": 11},
            {"tokensUsed": 9},
            {"timeUsedSeconds": 0},
            {"tokensUsed": "30"},
            {"timeUsedSeconds": True},
            {"tokensUsed": None},
            {"timeUsedSeconds": None},
        ]:
            with self.subTest(change=change):
                state.apply(event("thread/goal/updated", goal=notice | change))
                self.assertEqual(await self.read_goal(), original)

    async def test_clear_forgets_goal_usage_even_when_recreated_in_the_same_second(self):
        state = self.manager.require(T)
        self.wire.goal = native_goal()
        original = await self.read_goal()
        usage = dict(tokensUsed=90, timeUsedSeconds=5)
        state.apply(event("thread/goal/updated", goal=native_goal(**usage)))
        self.assertEqual(await self.read_goal(), original | usage)
        # The panel can miss the empty snapshot between a clear and a recreation.
        state.apply(event("thread/goal/cleared"))
        self.wire.goal = native_goal()
        self.assertEqual(await self.read_goal(), original)
        state.apply(event("thread/tokenUsage/updated", tokenUsage={"total": {"totalTokens": 800}}))
        self.assertEqual(await self.read_goal(), original)

    async def test_goal_revision_rejects_same_second_changes_without_native_mutation(self):
        original = self.wire.goal.copy()
        goal = await self.read_goal()
        self.assertRegex(goal["revision"], r"^[0-9a-f]{64}$")
        for changed, action in [
            ({"objective": "another device edited this"}, {"change": "edit", "objective": "stale"}),
            ({"status": "paused"}, {"change": "clear"}),
            ({"tokenBudget": 5000}, {"change": "pause"}),
            ({"createdAt": 1}, {"change": "clear"}),
        ]:
            with self.subTest(changed=changed):
                self.wire.goal = {**original, **changed}
                body = self.body(
                    **action, expectedUpdatedAt=goal["updatedAt"], expectedRevision=goal["revision"]
                )
                self.wire.calls.clear()
                response = await self.a.patch(self.base + "/goal", json=body)
                self.assertEqual(response.json()["state"], "rejected")
                self.assertEqual(
                    [m for m, _ in self.wire.calls if m.startswith("thread/goal/")], ["thread/goal/get"]
                )

    async def test_goal_revision_ignores_counters_and_never_reaches_native_params(self):
        goal = await self.read_goal()
        self.wire.goal.update(tokensUsed=123, timeUsedSeconds=10)
        self.assertEqual((await self.read_goal())["revision"], goal["revision"])
        body = self.body(
            change="edit", objective="updated", expectedUpdatedAt=1, expectedRevision=goal["revision"]
        )
        self.wire.calls.clear()
        path = self.base + "/goal"
        reply = await self.a.patch(path, json=body)
        self.assertEqual(reply.json()["state"], "confirmed")
        self.assertEqual((await self.a.patch(path, json=body)).json(), reply.json())
        different = await self.a.patch(path, json={**body, "expectedRevision": "f" * 64})
        self.assertEqual(different.status_code, 409)
        self.assertEqual(
            [(m, p) for m, p in self.wire.calls if m.startswith("thread/goal/")],
            [
                ("thread/goal/get", {"threadId": T}),
                ("thread/goal/set", {"threadId": T, "objective": "updated", "origin": "user"}),
            ],
        )

    async def test_goal_revision_validation_and_legacy_fingerprint(self):
        pause = self.body(change="pause", expectedUpdatedAt=1)
        # Exact JSON intent used by the journal before expectedRevision existed.
        self.assertEqual(GoalBody(**pause).model_dump(mode="json"), {**pause, "objective": None})
        for invalid in [
            {**pause, "expectedRevision": "a" * 63},
            {**pause, "expectedRevision": "A" * 64},
            self.body(change="create", objective="new", expectedRevision="a" * 64),
        ]:
            response = await self.a.patch(self.base + "/goal", json=invalid)
            self.assertEqual(response.status_code, 422, response.text)
        self.assertFalse(any(m.startswith("thread/goal/") for m, _ in self.wire.calls))

    async def test_goal_changes_are_current_authorized_explicit_and_not_replayed(self):
        path = self.base + "/goal"
        pause = self.body(change="pause", expectedUpdatedAt=1)
        self.assertEqual((await self.b.patch(path, json=pause)).status_code, 404)
        self.assertEqual((await self.a.patch(path, json=self.body(change="pause"))).status_code, 422)
        stale = await self.a.patch(path, json=self.body(change="pause", expectedUpdatedAt=2))
        self.assertEqual(stale.json()["state"], "rejected")
        for body in [
            pause,
            pause,
            self.body(change="resume", expectedUpdatedAt=2),
            self.body(change="edit", expectedUpdatedAt=3, objective="fixture next"),
            self.body(change="clear", expectedUpdatedAt=4),
            self.body(change="create", objective="fixture new"),
        ]:
            res = await self.a.patch(path, json=body)
            self.assertEqual(res.status_code, 200, res.text)
            self.assertEqual(res.json()["state"], "confirmed", res.text)
        calls = [(m, p) for m, p in self.wire.calls if m in ("thread/goal/set", "thread/goal/clear")]
        self.assertEqual(len(calls), 5)
        self.assertTrue(all(p["origin"] == "user" and p["threadId"] == T for _, p in calls))
        self.assertEqual(calls[0][1]["status"], "paused")
        self.assertEqual(self.wire.goal["objective"], "fixture new")
