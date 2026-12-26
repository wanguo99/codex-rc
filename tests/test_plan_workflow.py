"""HTTP and native-wire integration for an explicitly confirmed Plan-to-Goal flow."""

import asyncio
import json
from unittest.mock import patch
from uuid import uuid4

from catalog_fixture import CatalogFixture
from test_plan_proposals import event, plan, steps, turn
from test_sessions import OTHER, T, metadata


def native_mode(mode):
    return {
        "mode": mode,
        "settings": {"model": "fixture", "reasoning_effort": "high", "developer_instructions": None},
    }


def native_settings(mode):
    return {"model": "fixture", "effort": "high", "collaborationMode": native_mode(mode)}


def native_goal(**changes):
    return {
        "threadId": T,
        "objective": "Verify completion criteria",
        "status": "active",
        "updatedAt": 10,
        "createdAt": 10,
        "tokensUsed": 0,
        "timeUsedSeconds": 0,
        **changes,
    }


class PlanWorkflowTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.manager = self.runtime.active[self.ids[0]].manager
        self.wire = self.wires["alpha"]
        self.wire.goal = None
        self.failure = None
        self.omit_notice = False
        self.mode_masks = ["default", "plan"]
        self.native_thread = dict(metadata(), model="fixture", reasoningEffort="high")
        self.base = f"/api/v2/targets/{self.ids[0]}/threads/{T}"
        self.send = self.wire.send
        self.enterContext(patch.object(self.wire, "send", self.send_native))
        response = await self.a.post(self.base + "/resume", json=self.body())
        self.assertEqual(response.json()["state"], "confirmed", response.text)
        self.state = self.manager.require(T)
        self.wire.calls.clear()

    async def asyncTearDown(self):
        for wire in self.wires.values():
            self.assertFalse(
                any(method in {"turn/start", "turn/steer", "turn/interrupt"} for method, _ in wire.calls)
            )

    async def send_native(self, raw):
        """Extend the isolated wire, retaining the actual RPC reader and before-send checks."""
        msg = json.loads(raw)
        method = msg.get("method")
        params = msg.get("params", {})
        if method == "thread/resume":
            result = {
                "thread": self.native_thread,
                "model": "fixture",
                "reasoningEffort": "high",
                "collaborationMode": native_mode("default"),
                "initialTurnsPage": {"data": [turn("old", plan("Initial proposal"))]},
            }
        elif method == "thread/read":
            result = {"thread": self.native_thread}
        elif method == "collaborationMode/list":
            result = {"data": [{"mode": mode} for mode in self.mode_masks]}
        elif method == "thread/settings/update":
            result = {}
            if not self.omit_notice and self.failure != method:
                settings = native_settings(params["collaborationMode"]["mode"])
                await self.wire.q.put(json.dumps(event("thread/settings/updated", threadSettings=settings)))
        elif method == "thread/goal/set":
            if self.failure != method:
                self.wire.goal = native_goal(objective=params["objective"])
                await self.wire.q.put(json.dumps(event("thread/goal/updated", goal=self.wire.goal)))
            result = {"goal": self.wire.goal}
        else:
            return await self.send(raw)
        self.wire.calls.append((method, params))
        response = (
            {"error": {"code": -32000, "message": "fixture rejected"}}
            if self.failure == method
            else {"result": result}
        )
        await self.wire.q.put(json.dumps({"id": msg["id"], **response}))

    def body(self, **values):
        return {"connectionEpoch": self.manager.epoch, "operationId": str(uuid4()), **values}

    def writes(self):
        return [
            (method, params)
            for method, params in self.wire.calls
            if method in {"thread/settings/update", "thread/goal/set"}
        ]

    async def capability(self):
        response = await self.a.get(self.base + "/collaboration", params={"epoch": self.manager.epoch})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def details(self, section):
        response = await self.a.get(self.base + "/details", params={"section": section})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def submit(self, path, body, expected="confirmed"):
        response = await self.a.patch(self.base + path, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], expected, response.text)
        return response.json()

    def switch(self, mode="plan", **changes):
        return self.body(
            **{
                "collaborationMode": mode,
                "expectedModeRevision": self.state.collaboration.revision,
                **changes,
            }
        )

    def start_goal(self, **changes):
        return self.body(
            **{
                "change": "create",
                "objective": "Verify completion criteria",
                "expectedModeRevision": self.state.collaboration.revision,
                "expectedProposalRevision": self.state.proposals.revision,
                **changes,
            }
        )

    async def test_capabilities_and_details_are_scoped_and_dont_read_more_history(self):
        path = self.base + "/collaboration"
        query = {"epoch": self.manager.epoch}
        self.assertEqual((await self.b.get(path, params=query)).status_code, 404)
        self.assertEqual((await self.a.get(path, params={"epoch": "stale"})).status_code, 409)
        self.assertEqual(self.wire.calls, [])
        info = await self.capability()
        self.assertTrue(info["supported"])
        self.assertEqual(info["mode"], "default")
        self.assertRegex(info["revision"], "^[0-9a-f]{32}$")
        self.assertEqual(await self.capability(), info)
        detail = await self.details("plan")
        self.assertEqual(detail["proposal"]["text"], "Initial proposal")
        self.assertEqual(detail["thread"]["proposalRevision"], detail["proposal"]["revision"])
        self.assertNotIn("Initial proposal", json.dumps(detail["thread"]))
        self.assertNotIn("developer_instructions", json.dumps(detail))
        self.assertIsNone(detail["goal"])
        self.assertEqual(self.wire.calls, [("collaborationMode/list", {})])
        goal = await self.details("goal")
        self.assertIsNone(goal["proposal"])
        self.assertIsNone(goal["adoptedProposal"])
        self.assertEqual(self.wire.calls[-1], ("thread/goal/get", {"threadId": T}))
        self.state.attached = False
        self.assertEqual((await self.a.get(path, params=query)).status_code, 409)
        self.assertIsNone((await self.details("plan"))["proposal"])

    async def test_discuss_revise_switch_and_start_once_even_when_buttons_are_pressed_twice(self):
        enter = self.switch()
        receipt = await self.submit("/settings", enter)
        self.assertEqual(await self.submit("/settings", enter), receipt)
        info = await self.capability()
        self.assertEqual(info["mode"], "plan")
        self.assertNotEqual(info["revision"], enter["expectedModeRevision"])
        self.state.apply(event("turn/started", turn=turn("discussion", status="inProgress")))
        self.state.apply(event("item/plan/delta", turnId="discussion", itemId="proposal", delta="draft"))
        pending = await self.details("plan")
        self.assertTrue(pending["proposalPending"])
        self.assertEqual(pending["proposal"]["text"], "Initial proposal")
        self.assertIsNone(pending["thread"]["proposalRevision"])
        self.state.apply(event("item/completed", turnId="discussion", item=plan("Revised proposal")))
        self.state.apply(event("turn/completed", turn=turn("discussion")))
        self.state.apply(event("thread/status/changed", status={"type": "idle"}))
        revised = (await self.details("plan"))["proposal"]
        self.assertEqual(revised["text"], "Revised proposal")
        leave = self.switch("default", expectedProposalRevision=revised["revision"])
        await self.submit("/settings", leave)
        self.assertEqual((await self.capability())["mode"], "default")
        create = self.start_goal(expectedSwitchRevision=info["revision"])
        receipt = await self.submit("/goal", create)
        self.assertEqual(await self.submit("/goal", create), receipt)
        conflict = await self.a.patch(self.base + "/goal", json={**create, "objective": "Changed"})
        self.assertEqual(conflict.status_code, 409)
        await self.submit("/goal", self.start_goal(), "rejected")
        self.assertEqual(
            self.writes(),
            [
                ("thread/settings/update", {"threadId": T, "collaborationMode": native_mode("plan")}),
                ("thread/settings/update", {"threadId": T, "collaborationMode": native_mode("default")}),
                ("thread/goal/set", {"threadId": T, "origin": "user", "objective": create["objective"]}),
            ],
        )
        goal = await self.details("goal")
        self.assertEqual(goal["adoptedProposal"], revised)
        self.assertEqual(goal["goal"]["goal"]["objective"], create["objective"])
        self.state.apply(event("turn/started", turn=turn("work", status="inProgress")))
        self.state.apply(event("turn/plan/updated", turnId="work", plan=steps("completed")))
        self.state.apply(event("turn/completed", turn=turn("work")))
        self.state.apply(event("turn/started", turn=turn("later", status="inProgress")))
        self.state.apply(event("item/completed", turnId="later", item=plan("Another proposal")))
        details = await self.details("plan")
        self.assertEqual(details["lastPlan"]["turnId"], "work")
        self.assertIsNone(details["plan"])
        self.assertEqual(details["adoptedProposal"], revised)
        self.assertEqual(details["proposal"]["text"], "Another proposal")
        self.wire.goal = native_goal(objective="Another client edited the goal")
        self.assertIsNone((await self.details("goal"))["adoptedProposal"])
        self.assertIsNone((await self.details("plan"))["adoptedProposal"])

    async def test_incomplete_or_mixed_settings_and_goal_parameters_never_reach_native_writes(self):
        for invalid in (
            self.switch(model="fixture"),
            self.switch(effort="high"),
            self.switch(permissions="fixture"),
            self.switch(serviceTier=None),
            self.switch(expectedModeRevision=None),
            self.switch(expectedProposalRevision="b" * 64),
            self.switch(developer_instructions="not accepted"),
            self.body(collaborationMode="plan"),
        ):
            reply = await self.a.patch(self.base + "/settings", json=invalid)
            self.assertEqual(reply.status_code, 422, reply.text)
        for invalid in (
            self.start_goal(expectedModeRevision=None),
            self.start_goal(expectedProposalRevision=None),
            self.start_goal(expectedSwitchRevision=None),
            self.start_goal(expectedModeRevision="x" * 32),
            self.start_goal(expectedProposalRevision="x" * 64),
            self.start_goal(change="edit", expectedUpdatedAt=10),
            self.start_goal(objective="x" * 4001),
        ):
            reply = await self.a.patch(self.base + "/goal", json=invalid)
            self.assertEqual(reply.status_code, 422, reply.text)
        self.assertEqual(self.writes(), [])

    async def test_wrong_scope_stale_proofs_active_thread_and_existing_goals_are_rejected(self):
        body = self.start_goal()
        self.assertEqual((await self.b.patch(self.base + "/goal", json=body)).status_code, 404)
        other = f"/api/v2/targets/{self.ids[1]}/threads/{T}/goal"
        self.assertEqual((await self.a.patch(other, json=body)).status_code, 409)
        self.assertFalse(any(m == "thread/goal/set" for m, _ in self.wires["beta"].calls))
        await self.submit("/settings", self.switch(expectedModeRevision="0" * 32), "rejected")
        for invalid in (
            self.start_goal(expectedModeRevision="0" * 32),
            self.start_goal(expectedProposalRevision="0" * 64),
            self.start_goal(expectedSwitchRevision="0" * 32),
        ):
            await self.submit("/goal", invalid, "rejected")
        self.native_thread["status"] = {"type": "active", "activeFlags": []}
        await self.submit("/goal", self.start_goal(), "rejected")
        await self.submit("/settings", self.switch(), "rejected")
        self.native_thread["status"] = {"type": "idle"}
        self.wire.goal = native_goal(threadId=OTHER)
        await self.submit("/goal", self.start_goal(), "rejected")
        self.wire.goal = native_goal(status="complete")
        await self.submit("/goal", self.start_goal(), "rejected")
        self.wire.goal = native_goal()
        await self.submit("/settings", self.switch(), "rejected")
        self.assertEqual(self.writes(), [])

    async def test_intervening_create_and_clear_invalidate_even_a_delayed_default_mode_request(self):
        # The browser already checked control, but PATCH /goal has not entered
        # the server lock yet. Looking only for an existing goal is insufficient.
        delayed = self.start_goal()
        self.state.apply(event("thread/goal/updated", goal=native_goal()))
        self.state.apply(event("thread/goal/cleared"))
        self.assertIsNone((await self.details("goal"))["goal"]["goal"])
        self.assertNotEqual(self.state.collaboration.revision, delayed["expectedModeRevision"])
        await self.submit("/goal", delayed, "rejected")
        self.assertEqual(self.writes(), [])
        await self.submit("/goal", self.start_goal())
        self.assertEqual([method for method, _ in self.writes()], ["thread/goal/set"])

    async def test_other_client_wins_before_dispatch(self):
        call = self.manager.rpc.call

        async def race(method, params, **kwargs):
            if method == "thread/settings/update":
                self.state.apply(event("thread/goal/updated", goal=native_goal()))
            if method == "thread/goal/set":
                self.state.apply(event("thread/settings/updated", threadSettings=native_settings("plan")))
            return await call(method, params, **kwargs)

        with patch.object(self.manager.rpc, "call", race):
            await self.submit("/settings", self.switch(), "rejected")
            await self.submit("/goal", self.start_goal(), "rejected")
        self.assertEqual(self.state.collaboration.mode, "plan")
        self.assertEqual(self.writes(), [])

    async def test_missing_capability_never_falls_back_to_a_prompt(self):
        self.mode_masks = ["default"]
        self.assertFalse((await self.capability())["supported"])
        await self.submit("/settings", self.switch(), "rejected")
        self.assertEqual(self.writes(), [])

    async def test_changed_during_goal_read_is_unavailable_instead_of_verified_empty(self):
        call = self.manager.rpc.call

        async def race(method, params, **kwargs):
            result = await call(method, params, **kwargs)
            if method == "thread/goal/get":
                self.state.apply(event("thread/goal/updated", goal=native_goal()))
            return result

        with patch.object(self.manager.rpc, "call", race):
            detail = await self.details("goal")
        self.assertIsNone(detail["goal"])
        self.assertGreater(detail["thread"]["goalRevision"], 0)
        self.assertIsNone((await self.details("goal"))["goal"]["goal"])
        self.assertEqual(self.writes(), [])

    async def test_empty_ack_without_notice_is_uncertain_and_is_not_replayed(self):
        self.omit_notice = True
        body = self.switch()
        with patch("codex_rc.usage.MODE_NOTIFICATION_SECONDS", 0.01):
            receipt = await self.submit("/settings", body, "unknown")
            self.assertEqual(await self.submit("/settings", body, "unknown"), receipt)
        self.assertFalse((await self.capability())["supported"])
        self.assertEqual(len(self.writes()), 1)

    async def test_exit_succeeds_create_is_uncertain_no_extra_send_or_rollback(self):
        await self.submit("/settings", self.switch())
        await self.submit("/goal", self.start_goal(), "rejected")
        leave = self.switch("default", expectedProposalRevision=self.state.proposals.revision)
        await self.submit("/settings", leave)
        self.failure = "thread/goal/set"
        body = self.start_goal(expectedSwitchRevision=leave["expectedModeRevision"])
        await self.submit("/goal", body, "unknown")
        await self.submit("/goal", body, "unknown")
        self.assertEqual((await self.capability())["mode"], "default")
        self.assertIsNone((await self.details("plan"))["adoptedProposal"])
        self.assertEqual(
            [m for m, _ in self.writes()],
            ["thread/settings/update", "thread/settings/update", "thread/goal/set"],
        )

    async def test_concurrent_goal_submissions_share_one_operation_and_one_native_dispatch(self):
        body = self.start_goal()
        responses = await asyncio.gather(
            self.a.patch(self.base + "/goal", json=body),
            self.a.patch(self.base + "/goal", json=body),
        )
        for response in responses:
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["operationId"], body["operationId"])
            self.assertIn(response.json()["state"], ("submitting", "confirmed"))
        await self.submit("/goal", body)
        self.assertEqual([m for m, _ in self.writes()], ["thread/goal/set"])

    async def test_other_client_cleared_the_goal_before_native_result_arrived(self):
        call = self.manager.rpc.call

        async def cleared_before_reply(method, params, **kwargs):
            result = await call(method, params, **kwargs)
            if method == "thread/goal/set":
                self.wire.goal = None
                self.state.apply(event("thread/goal/cleared"))
            return result

        body = self.start_goal()
        with patch.object(self.manager.rpc, "call", cleared_before_reply):
            await self.submit("/goal", body, "unknown")
        self.assertIsNone((await self.details("plan"))["adoptedProposal"])
        await self.submit("/goal", body, "unknown")
        self.assertEqual([m for m, _ in self.writes()], ["thread/goal/set"])
