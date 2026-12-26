"""Isolated task progress, per-child authorisation and explicit Goal changes."""

from uuid import uuid4

from catalog_fixture import CatalogFixture
from test_child_approvals import spawned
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
        self.assertEqual((await self.a.get(path, params={"epoch": "old"})).status_code, 409)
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
