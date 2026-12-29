"""Native Plan item, step, adoption and bounded history projection tests."""

import json
import unittest
from unittest.mock import AsyncMock

from codex_rc.domain import MAX_TEXT, ThreadState
from codex_rc.history_search import HistorySearch
from codex_rc.server.live_transcript import activity_projection, live_patch, live_projection
from codex_rc.sessions import Conflict, SessionManager
from test_sessions import OTHER, T, history_pages, metadata


def plan(text, ident="proposal"):
    return {"type": "plan", "id": ident, "text": text}


def turn(ident, *items, status="completed"):
    return {"id": ident, "status": status, "items": list(items)}


def event(method, **params):
    return {"method": method, "params": {"threadId": T, **params}}


def steps(status):
    return [{"step": "Verify scoped fixture", "status": status}]


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.state = ThreadState(T, metadata(), attached=True)
        self.plans = self.state.proposals

    def start(self, ident):
        self.state.apply(event("turn/started", turn=turn(ident, status="inProgress")))

    def finish(self, ident, *items, status="completed"):
        self.state.apply(event("turn/completed", turn=turn(ident, *items, status=status)))

    def test_streaming_plan_is_a_chat_reply_and_steps_stay_separate(self):
        self.start("a")
        self.state.apply(event("turn/plan/updated", turnId="a", plan=steps("pending")))
        self.state.apply(event("item/plan/delta", turnId="a", itemId="proposal", delta="# Draft"))
        first = live_projection(self.state)
        self.assertEqual(first[0]["items"][0]["type"], "agentMessage")
        self.assertEqual(first[0]["items"][0]["text"], "# Draft")
        self.assertFalse(first[0]["hasActivity"])
        self.state.apply(event("item/plan/delta", turnId="a", itemId="proposal", delta=" body"))
        patch = live_patch(first, live_projection(self.state))
        self.assertEqual(patch["turns"][0]["items"][0]["delta"], " body")
        self.finish("a", plan("# Final"))
        self.assertEqual([i["text"] for i in live_projection(self.state)[0]["items"]], ["# Final"])
        self.assertEqual(activity_projection(self.state)["items"], [])
        self.assertEqual(self.state.turns["a"]["items"][0]["type"], "plan")
        self.assertEqual(self.plans.proposal["text"], "# Final")

    def test_authoritative_item_replaces_deltas_and_revisions_follow_only_content(self):
        self.start("a")
        self.state.apply(event("item/started", turnId="a", item=plan("")))
        delta = event("item/plan/delta", turnId="a", itemId="proposal", delta="temporary")
        self.state.apply(delta)
        self.assertTrue(self.state.summary()["proposalPending"])
        self.assertIsNone(self.plans.proposal)
        self.state.apply(event("item/completed", turnId="a", item=plan("first")))
        revision = self.plans.revision
        self.assertRegex(revision, "^[0-9a-f]{64}$")
        self.assertEqual(self.state.summary()["proposalRevision"], revision)
        self.assertFalse(self.state.summary()["proposalPending"])
        self.state.apply(delta)
        self.state.apply(event("item/started", turnId="a", item=plan("")))
        self.assertEqual(self.state.turns["a"]["items"][0]["text"], "first")
        self.finish("a")
        self.start("b")
        self.state.apply(event("item/completed", turnId="b", item=plan("first", "repeated")))
        self.finish("b")
        self.assertEqual(self.plans.revision, revision)
        self.assertEqual(self.plans.proposal["itemId"], "repeated")
        self.start("c")
        self.state.apply(event("item/plan/delta", turnId="c", itemId="new", delta="incomplete"))
        self.assertIsNone(self.plans.revision)
        self.assertEqual(self.plans.proposal["text"], "first")
        for wrong in [{"threadId": OTHER, "turnId": "c"}, {"turnId": "a"}]:
            self.state.apply(event("item/completed", **wrong, item=plan("wrong", "new")))
        self.assertTrue(self.plans.pending)
        self.state.apply(event("item/completed", turnId="c", item=plan("revised", "new")))
        self.finish("c")
        self.assertEqual(self.plans.proposal["text"], "revised")
        self.assertNotEqual(self.plans.revision, revision)
        self.state.apply(delta)
        self.finish("a", plan("stale"))
        self.assertEqual(self.plans.proposal["turnId"], "c")
        self.assertNotIn("revised", json.dumps(self.state.summary()))

    def test_only_completed_native_plans_survive_terminal_events(self):
        self.start("initial")
        self.finish("initial", plan("accepted"))
        for status in ("failed", "interrupted", "completed"):
            self.start(status)
            self.state.apply(event("item/plan/delta", turnId=status, itemId="proposal", delta="draft"))
            if status != "completed":
                self.state.apply(event("item/completed", turnId=status, item=plan("cancelled")))
            self.finish(status, status=status)
            self.assertFalse(self.plans.pending)
            self.assertEqual(self.plans.proposal["text"], "accepted")
        self.start("clarification")
        self.state.apply(
            event(
                "item/completed",
                turnId="clarification",
                item={"id": "text", "type": "agentMessage", "text": "<proposed_plan>fake</proposed_plan>"},
            )
        )
        self.finish("clarification")
        self.assertEqual(self.plans.proposal["text"], "accepted")

    def test_earlier_item_replay_cannot_replace_a_newer_item_in_the_same_turn(self):
        self.start("discussion")
        original = event("item/completed", turnId="discussion", item=plan("earlier", "a"))
        self.state.apply(original)
        self.state.apply(event("item/completed", turnId="discussion", item=plan("revised", "b")))
        self.state.apply(original)
        self.assertEqual(self.plans.proposal["text"], "revised")
        # Even if the next turn starts without a turn/completed notification,
        # the complete native item is still a valid proposal.
        self.start("next")
        self.finish("next")
        self.assertEqual(self.plans.proposal["text"], "revised")

    def test_hydrate_uses_newest_complete_plan_and_never_replaces_live_final(self):
        self.state.hydrate(
            {
                "data": [
                    turn("current", plan("draft"), status="inProgress"),
                    turn("failed", plan("not accepted"), status="failed"),
                    turn("recent", plan("v1", "earlier"), plan("v2")),
                    turn("older", plan("old")),
                ]
            }
        )
        self.assertEqual(self.plans.proposal["text"], "v2")
        self.assertTrue(self.plans.pending)
        self.state.apply(event("item/completed", turnId="current", item=plan("live")))
        self.finish("current")
        self.state.hydrate({"data": [turn("older", plan("stale"))]})
        self.assertEqual(self.plans.proposal["text"], "live")
        self.assertFalse(self.plans.pending)

    def test_unverified_or_truncated_items_cannot_start_a_goal(self):
        for item in (
            plan(""),
            plan(["not text"]),
            plan("text", "x" * 129),
            plan("text") | {"status": "inProgress"},
            plan("text") | {"truncatedText": True},
            plan("text") | {"truncated": True},
            plan("字" * (MAX_TEXT + 1)),
        ):
            state = ThreadState(T, metadata(), attached=True)
            state.hydrate({"data": [turn("recent", item), turn("older", plan("older"))]})
            self.assertIsNone(state.proposals.revision)
            if state.proposals.proposal:
                self.assertTrue(state.proposals.proposal["truncated"])
                self.assertLessEqual(len(state.proposals.proposal["text"]), MAX_TEXT)
                self.assertRegex(state.summary()["planRevision"], "^[0-9a-f]{64}$")
        for partial in ({"truncatedItems": True}, {"itemsView": "summary"}):
            self.state.hydrate(
                {"data": [turn("gap", plan("short preview")) | partial, turn("older", plan("old"))]}
            )
            self.assertIsNone(self.plans.proposal)
        self.state.hydrate({"data": [turn("ok", plan("文" * MAX_TEXT))]})
        self.assertIsNotNone(self.plans.revision)
        self.assertFalse(self.plans.proposal["truncated"])

    def test_execution_steps_are_separate_and_previous_snapshot_is_bounded(self):
        self.start("a")
        self.state.apply(event("turn/plan/updated", turnId="a", plan=steps("pending")))
        original = self.state.summary()["planRevision"]
        self.assertRegex(original, "^[0-9a-f]{64}$")
        update = event("turn/plan/updated", turnId="a", plan=steps("completed"))
        self.state.apply(update)
        complete = self.state.summary()["planRevision"]
        self.assertNotEqual(complete, original)
        self.state.apply(update)
        self.assertEqual(self.state.summary()["planRevision"], complete)
        self.finish("a")
        self.start("b")
        self.assertIsNone(self.state.task_plan)
        self.assertEqual(self.state.last_plan, {"turnId": "a", "steps": steps("completed")})
        self.assertNotEqual(self.state.summary()["planRevision"], complete)
        self.state.apply(update)
        self.assertIsNone(self.state.task_plan)
        self.state.apply(event("turn/plan/updated", turnId="b", plan=steps("inProgress")))
        self.assertEqual(self.state.task_plan["turnId"], "b")
        self.assertEqual(self.state.last_plan["turnId"], "a")
        self.assertNotIn("Verify scoped fixture", json.dumps(self.state.summary()))
        self.finish("b")
        self.start("c")
        self.assertEqual(self.state.last_plan["turnId"], "b")
        self.assertIsNone(self.plans.proposal)

    def test_hydration_moves_steps_only_when_the_latest_turn_changes(self):
        self.start("a")
        self.state.apply(event("turn/plan/updated", turnId="a", plan=steps("completed")))
        original = self.state.summary()["planRevision"]
        self.state.hydrate({"data": [turn("a"), turn("older")]})
        self.assertEqual(self.state.summary()["planRevision"], original)
        self.assertIsNone(self.state.last_plan)
        self.state.hydrate({"data": [turn("b", status="inProgress"), turn("a")]})
        self.assertIsNone(self.state.task_plan)
        self.assertEqual(self.state.last_plan, {"turnId": "a", "steps": steps("completed")})
        archived = self.state.summary()["planRevision"]
        self.assertNotEqual(archived, original)
        for turn_id, thread_id in [("a", T), ("b", OTHER)]:
            self.state.apply(event("turn/plan/updated", threadId=thread_id, turnId=turn_id, plan=[]))
        self.assertEqual(self.state.summary()["planRevision"], archived)
        self.state.apply(event("turn/plan/updated", turnId="b", plan=steps("pending")))
        self.assertEqual(self.state.task_plan, {"turnId": "b", "steps": steps("pending")})
        revision = self.state.summary()["planRevision"]
        self.state.apply(event("turn/plan/updated", turnId="b", plan=[]))
        self.assertEqual(self.state.task_plan, {"turnId": "b", "steps": steps("pending")})
        self.assertEqual(self.state.last_plan, {"turnId": "a", "steps": steps("completed")})
        self.assertEqual(self.state.summary()["planRevision"], revision)

    def test_adopted_plan_is_frozen_and_bound_to_the_observed_native_goal(self):
        self.state.hydrate({"data": [turn("a", plan("adopted"))]})
        goal = {"threadId": T, "createdAt": 10, "objective": "Test adoption", "status": "active"}
        before = self.state.summary()["planRevision"]
        self.plans.bind_goal(self.plans.proposal, goal)
        self.assertNotEqual(before, self.state.summary()["planRevision"])
        self.start("b")
        self.finish("b", plan("new draft"))
        paused = dict(goal, status="paused", tokensUsed=12, tokenBudget=15)
        self.state.apply(event("thread/goal/updated", goal=paused))
        self.assertEqual(self.plans.for_goal(paused)["text"], "adopted")
        self.assertEqual(self.plans.adopted["text"], "adopted")
        self.assertEqual(self.plans.proposal["text"], "new draft")
        for changed in (
            None,
            {},
            dict(goal, threadId=OTHER),
            dict(goal, createdAt=11),
            dict(goal, objective="edited"),
        ):
            self.plans.bind_goal(self.plans.proposal, goal)
            self.assertIsNone(self.plans.for_goal(changed))
            self.assertIsNone(self.plans.adopted)
            self.assertIsNone(self.plans.for_goal(goal))
        self.plans.bind_goal(self.plans.proposal, goal)
        self.state.apply(event("thread/goal/cleared", threadId=OTHER))
        self.assertIsNotNone(self.plans.for_goal(goal))
        self.state.apply(event("thread/goal/cleared"))
        self.assertIsNone(self.plans.for_goal(goal))
        self.plans.bind_goal(self.plans.proposal, goal)
        self.state.apply(event("thread/goal/updated", goal=dict(goal, objective="edited")))
        self.assertIsNone(self.plans.for_goal(goal))
        self.assertIsNone(ThreadState(T, metadata(), attached=True).proposals.for_goal(goal))


class HistoryProposalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager = SessionManager(frozenset({T}))
        self.state = self.manager.states[T] = ThreadState(T, metadata(), attached=True)
        self.manager.connected = True
        self.manager.rpc = AsyncMock()

    async def test_history_splits_commands_from_plan_body(self):
        command = {"id": "cmd", "type": "commandExecution", "command": "pwd"}
        self.manager.rpc.call.side_effect = history_pages(
            self, [{"turnId": "a", "item": item} for item in [plan("## Proposal"), command]]
        )
        page = await self.manager.history.transcript(T, None)
        self.assertTrue(page["turns"][0]["hasActivity"])
        self.assertEqual([i["text"] for i in page["turns"][0]["items"]], ["## Proposal"])
        activity = await self.manager.history.turn_activity(T, "a", None, 10)
        self.assertEqual([i["id"] for i in activity["items"]], ["cmd"])
        self.manager.rpc.call.side_effect = None
        self.manager.rpc.call.return_value = {
            "data": [{"turnId": "a", "item": plan("## Proposal")}],
            "nextCursor": None,
        }
        hits = await HistorySearch(self.manager).page(T, "proposal", None)
        self.assertEqual([(m["itemId"], m["role"]) for m in hits["matches"]], [("proposal", "agent")])

    async def test_goal_notices_are_not_superseded_by_the_resume_history_page(self):
        self.state.attached = False
        goal = {
            "threadId": T,
            "objective": "Synthetic",
            "createdAt": 1,
            "updatedAt": 2,
            "status": "active",
            "tokensUsed": 123,
            "timeUsedSeconds": 4,
        }

        async def request(method, params):
            self.assertEqual(method, "thread/resume")
            self.manager.event(event("thread/goal/updated", goal=goal), 1)
            self.manager.event(event("thread/goal/cleared"), 2)
            return {"thread": metadata(), "initialTurnsPage": {"data": [turn("a", plan("steps"))]}}, 3

        self.manager.rpc.request.side_effect = request
        await self.manager.attach(self.state)
        self.assertTrue(self.state.attached)
        self.assertEqual(self.state.summary()["goalRevision"], 2)
        self.assertIsNone(self.state.goal_usage)
        self.manager.rpc.call.assert_not_awaited()

    async def test_buffered_native_item_wins_over_partial_attachment_without_extra_reads(self):
        self.state.attached = False

        async def request(method, params):
            self.assertEqual(method, "thread/resume")
            self.manager.event(event("item/completed", turnId="a", item=plan("final")), 2)
            self.manager.event(event("turn/plan/updated", turnId="a", plan=steps("pending")), 3)
            page = {"data": [turn("a", plan("partial"), status="inProgress")], "nextCursor": None}
            return {"thread": metadata(), "initialTurnsPage": page}, 4

        self.manager.rpc.request.side_effect = request
        await self.manager.attach(self.state)
        self.assertTrue(self.state.attached)
        self.assertEqual(self.state.proposals.proposal["text"], "final")
        self.assertEqual(self.state.task_plan["steps"], steps("pending"))
        self.manager.rpc.call.assert_not_awaited()

    async def test_attachment_keeps_only_steps_before_the_latest_turn_finished(self):
        self.state.attached = False
        final = steps("completed") + [{"step": "Separate stage", "status": "pending"}]

        async def request(method, params):
            self.assertEqual(method, "thread/resume")
            self.manager.event(event("turn/started", turn=turn("a", status="inProgress")), 1)
            self.manager.event(event("turn/plan/updated", turnId="a", plan=steps("inProgress")), 2)
            self.manager.event(event("turn/plan/updated", turnId="a", plan=final), 3)
            self.manager.event(event("turn/plan/updated", turnId="older", plan=steps("completed")), 4)
            self.manager.event(event("turn/plan/updated", turnId="a", threadId=OTHER, plan=[]), 5)
            self.manager.event(event("turn/completed", turn=turn("a")), 6)
            self.manager.event(event("turn/plan/updated", turnId="a", plan=[]), 7)
            page = {"data": [turn("a", plan("proposal"))], "nextCursor": "previous"}
            return {"thread": metadata(), "initialTurnsPage": page}, 8

        async def older(method, params):
            self.assertEqual(method, "thread/turns/list")
            self.manager.event(event("turn/plan/updated", turnId="a", plan=steps("pending")), 9)
            return {"data": [turn("older", plan("older"))], "nextCursor": None}

        self.manager.rpc.request.side_effect = request
        self.manager.rpc.call.side_effect = older
        await self.manager.attach(self.state)
        self.assertTrue(self.state.attached)
        self.assertIsNone(self.state.active_turn)
        self.assertEqual(self.state.task_plan, {"turnId": "a", "steps": final})
        self.assertIsNone(self.state.last_plan)
        self.assertEqual(self.manager.rpc.call.await_count, 1)
        self.manager.event(event("turn/plan/updated", turnId="a", plan=[]), 10)
        self.assertEqual(self.state.task_plan["steps"], final)
        self.manager.event(event("turn/started", turn=turn("b", status="inProgress")), 11)
        self.assertIsNone(self.state.task_plan)
        self.assertEqual(self.state.last_plan, {"turnId": "a", "steps": final})

    async def test_buffered_empty_update_keeps_latest_valid_steps_and_rejects_older_turns(self):
        self.state.attached = False

        async def request(method, params):
            self.manager.event(event("turn/plan/updated", turnId="a", plan=steps("completed")), 1)
            self.manager.event(event("turn/plan/updated", turnId="a", plan=[]), 2)
            self.manager.event(event("turn/plan/updated", turnId="older", plan=steps("completed")), 3)
            self.manager.event(event("turn/completed", turn=turn("a")), 4)
            return {"thread": metadata(), "initialTurnsPage": {"data": [turn("a")]}}, 5

        self.manager.rpc.request.side_effect = request
        await self.manager.attach(self.state, history_seconds=0)
        self.assertTrue(self.state.attached)
        self.assertEqual(self.state.task_plan, {"turnId": "a", "steps": steps("completed")})
        self.assertIsNone(self.state.last_plan)
        self.assertIsNotNone(self.state.summary()["planRevision"])

    async def test_already_finished_head_rejects_late_steps_even_before_the_snapshot(self):
        self.state.attached = False
        self.state.apply(event("turn/started", turn=turn("a", status="inProgress")))
        self.state.apply(event("turn/plan/updated", turnId="a", plan=steps("inProgress")))
        self.state.apply(event("turn/completed", turn=turn("a", status="interrupted")))
        revision = self.state.proposals.plan_revision

        async def request(method, params):
            self.manager.event(event("turn/plan/updated", turnId="a", plan=steps("completed")), 1)
            page = {"data": [turn("a", status="interrupted")]}
            return {"thread": metadata(), "initialTurnsPage": page}, 2

        self.manager.rpc.request.side_effect = request
        await self.manager.attach(self.state, history_seconds=0)
        self.assertTrue(self.state.attached)
        self.assertIsNone(self.state.active_turn)
        self.assertEqual(self.state.task_plan, {"turnId": "a", "steps": steps("inProgress")})
        self.assertEqual(self.state.proposals.plan_revision, revision)

    async def test_revoked_thread_does_not_publish_buffered_steps(self):
        self.state.attached = False

        async def request(method, params):
            self.manager.event(event("turn/plan/updated", turnId="a", plan=steps("completed")), 1)
            self.manager.allowlist = frozenset({OTHER})
            return {"thread": metadata(), "initialTurnsPage": {"data": [turn("a")]}}, 2

        self.manager.rpc.request.side_effect = request
        await self.manager.attach(self.state, history_seconds=0)
        self.assertFalse(self.state.attached)
        self.assertIsNone(self.state.task_plan)

    async def test_buffered_steps_do_not_cross_account_change(self):
        self.state.attached = False

        async def request(method, params):
            self.manager.event(event("turn/plan/updated", turnId="a", plan=steps("completed")), 1)
            self.manager.event({"method": "account/updated", "params": {}}, 2)
            return {"thread": metadata(), "initialTurnsPage": {"data": [turn("a")]}}, 3

        self.manager.rpc.request.side_effect = request
        await self.manager.attach(self.state, history_seconds=0)
        self.assertFalse(self.state.attached)
        self.assertIsNone(self.state.task_plan)
        self.assertNotIn(T, self.manager.states)

    async def test_only_contiguous_authorized_history_pages_restore_a_missing_plan(self):
        self.manager.rpc.call.side_effect = history_pages(
            self,
            [
                {"turnId": "head", "item": {"type": "agentMessage", "id": "reply", "text": "Hello"}},
                {"turnId": "recent", "item": plan("recent")},
                {"turnId": "old", "item": plan("old")},
            ],
        )
        read = self.manager.history.transcript
        page = await read(T, None)
        self.assertIsNone(self.state.proposals.proposal)
        await read(T, json.dumps(["before:recent", None, None]))
        self.assertIsNone(self.state.proposals.proposal)
        older = await read(T, page["nextCursor"])
        self.assertEqual(self.state.proposals.proposal["text"], "recent")
        (reply,) = older["turns"][-1]["items"]
        self.assertEqual((reply["id"], reply["type"], reply["text"]), ("proposal", "agentMessage", "recent"))
        self.assertEqual(self.manager.rpc.call.await_count, 8)
        self.assertTrue(
            all(
                call.args[0] in ("thread/turns/list", "thread/items/list")
                for call in self.manager.rpc.call.await_args_list
            )
        )

    async def test_late_page_and_lost_authorization_do_not_publish_old_plan(self):
        rows = [{"turnId": "old", "item": plan("old")}]
        read = history_pages(self, rows)

        async def delayed(method, params, **kwargs):
            result = await read(method, params, **kwargs)
            if method == "thread/items/list":
                self.state.apply(event("turn/started", turn=turn("live", status="inProgress")))
                self.state.apply(event("item/completed", turnId="live", item=plan("new")))
            return result

        self.manager.rpc.call.side_effect = delayed
        await self.manager.history.transcript(T, None)
        self.assertEqual(self.state.proposals.proposal["text"], "new")
        self.state = self.manager.states[T] = ThreadState(T, metadata(), attached=True)

        async def revoked(method, params, **kwargs):
            result = await read(method, params, **kwargs)
            if method == "thread/items/list":
                self.manager.allowlist = frozenset({OTHER})
            return result

        self.manager.rpc.call.side_effect = revoked
        with self.assertRaises(Conflict):
            await self.manager.history.transcript(T, None)
        self.assertIsNone(self.state.proposals.proposal)
