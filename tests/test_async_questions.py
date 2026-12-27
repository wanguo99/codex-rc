from __future__ import annotations

import unittest
from itertools import compress, product
from unittest.mock import AsyncMock, Mock

from codex_rc.async_questions import (
    ASYNC_QUESTION,
    MAX_DISMISSALS,
    DismissedQuestions,
    parse_replies,
    question_identity,
)
from codex_rc.domain import Conflict, ThreadState, display_item
from codex_rc.sessions import SessionManager
from codex_rc.rpc import RpcError

THREAD = "fixture-thread"


def meta(status="active"):
    return {
        "id": THREAD,
        "cwd": "/fixture/project",
        "source": "cli",
        "status": {"type": status, "activeFlags": []},
        "canAcceptDirectInput": True,
        "updatedAt": 1,
    }


def question(ident="fixture-call", titles=("Select",)):
    return {
        "type": "agentMessage",
        "id": ident,
        "text": "Fixture question",
        "delivery": "async",
        "questions": [{"title": title, "options": ["A", "B"]} for title in titles],
    }


def response(text, ident="fixture-user"):
    return {"type": "userMessage", "id": ident, "content": [{"type": "text", "text": text}]}


class AsyncQuestionStateTests(unittest.TestCase):
    def test_explicit_skip_is_independent_of_an_answer_and_one_question_only(self):
        state = ThreadState(THREAD, meta(), attached=True)
        prompt = question("first", ("Same title", "Same title"))
        state.remember_async_item(prompt)
        first, second = state.async_pending.values()
        closed = DismissedQuestions(b"synthetic")
        closed.remember(first.dismissal_marker(closed.key))
        state.restore_dismissals(closed)
        self.assertEqual(list(state.async_pending.values()), [second])
        self.assertFalse(state.answered_questions)
        self.assertEqual(state.summary()["pendingCount"], 1)
        self.assertEqual(state.summary()["pendingKeys"], [second.key])
        state.remember_async_item(prompt)
        state.hydrate({"data": [{"id": "one", "items": [prompt, response("unrelated")]}]})
        self.assertEqual(list(state.async_pending), [second.key])
        state.remember_async_item(question("first", ("Same title", "Same title", "New")))
        self.assertNotIn(first.key, state.async_pending)
        self.assertEqual(len(state.async_pending), 2)
        state.remember_async_item(prompt)
        state.remember_async_item(response(second.reply_text({second.question["id"]: ["B"]})))
        self.assertFalse(state.public_pending())
        self.assertFalse(state.summary()["needsAttention"])
        self.assertEqual(list(state.answered_questions), [second.question["id"]])
        # A genuine reply from a different client is still recorded.
        state.remember_async_item(response(first.reply_text({first.question["id"]: ["A"]})))
        self.assertIn(first.question["id"], state.answered_questions)

    def test_dismissal_follows_exact_prompt_and_options_and_is_bounded(self):
        state = ThreadState(THREAD, meta(), attached=True)
        prompt = question()
        state.remember_async_item(prompt)
        (req,) = state.async_pending.values()
        closed = DismissedQuestions(b"fixture")
        closed.remember(req.dismissal_marker(closed.key))
        state.restore_dismissals(closed)
        changed = question()
        changed["questions"][0]["options"].reverse()
        for edit in (question(titles=("Changed",)), changed):
            state.remember_async_item(edit)
            self.assertIn(req.key, state.async_pending)
            state.remember_async_item(prompt)
            self.assertFalse(state.async_pending)
        state.remember_async_item(question("other"))
        self.assertEqual(len(state.async_pending), 1)
        for i in range(MAX_DISMISSALS):
            closed.remember(i.to_bytes(32, "big"))
        self.assertEqual(len(closed.markers), MAX_DISMISSALS)
        self.assertFalse(closed.contains(req))

    def test_group_updates_keep_question_order_and_bound_whole_prompts(self):
        state = ThreadState(THREAD, meta(), attached=True)
        state.remember_async_item(question("first", ("One",)))
        state.remember_async_item(question("second", ("New",)))
        state.remember_async_item(question("first", ("One", "Two", "Three")))

        def titles():
            return [card["questions"][0]["question"] for card in state.public_pending()]

        self.assertEqual(titles(), ["New", "One", "Two", "Three"])
        state.remember_async_item(question("first", ("One", "Two")))
        self.assertEqual(titles(), ["New", "One", "Two"])
        for index in range(15):
            state.remember_async_item(question(str(index), ("X", "Y")))
        self.assertEqual(titles(), ["X", "Y"] * 15 + ["New"])
        state.remember_async_item(question("bad", ("OK", "")))
        state.remember_async_item(question("too-many", ("OK",) * 17))
        self.assertEqual(titles(), ["X", "Y"] * 15 + ["New"])

    def test_plain_input_leaves_all_question_groups_and_native_requests_pending(self):
        state = ThreadState(THREAD, meta(), attached=True, active_turn="turn")
        other = ThreadState("other", meta() | {"id": "other"}, attached=True)
        first, latest = question("first"), question("latest", ("One", "Two"))
        state.remember_async_item(first)
        state.remember_async_item(latest)
        other.remember_async_item(latest)
        for index, method in enumerate(
            [
                "item/tool/requestUserInput",
                "item/commandExecution/requestApproval",
                "item/permissions/requestApproval",
            ]
        ):
            state.apply({"method": method, "id": index, "params": {"turnId": "turn"}})
        # Even a literal option label is ordinary chat outside a question reply.
        answer = response("A")
        before = state.public_pending()
        for method in ("item/started", "item/completed"):
            state.apply({"method": method, "params": {"turnId": "turn", "item": answer}})
            self.assertEqual(state.public_pending(), before)
        state.remember_async_item(latest)
        state.remember_async_item(response("More context", "follow-up"))
        self.assertEqual(state.public_pending(), before)
        self.assertEqual(state.summary()["pendingCount"], 6)
        self.assertEqual([req.item_id for req in other.async_pending.values()], ["latest", "latest"])
        self.assertEqual([req.request_id for req in state.pending.values()], [0, 1, 2])
        self.assertEqual(state.answered_questions, {})
        self.assertTrue(state.summary()["needsAttention"])

    def test_plain_messages_preserve_questions_across_turns_and_restart(self):
        prompt, answer = question(), response("Here is my answer")
        for separate in (False, True):
            with self.subTest(separate=separate):
                page = {"data": [{"id": "one", "items": [response("Start", "initial"), prompt]}]}
                state = ThreadState(THREAD, meta(), attached=True)
                state.apply({"method": "item/completed", "params": {"turnId": "one", "item": prompt}})
                state.hydrate(page)
                self.assertTrue(state.summary()["needsAttention"])
                if separate:
                    page["data"].insert(0, {"id": "two", "items": [answer]})
                else:
                    page["data"][0]["items"].append(answer)
                for client in (state, ThreadState(THREAD, meta(), attached=True)):
                    client.hydrate(page)
                    client.hydrate(page)
                    self.assertTrue(client.summary()["needsAttention"])
                    (pending,) = client.public_pending()
                    self.assertEqual(pending["questions"][0]["id"], question_identity(prompt["id"], 0))
                    self.assertEqual(client.answered_questions, {})

    def test_reconnect_recovers_all_questions_despite_interleaved_text_and_missed_events(self):
        items = [question("first"), question("latest"), response("Terminal reply"), question("new")]
        for mask in product((False, True), repeat=len(items)):
            with self.subTest(events=mask):
                state = ThreadState(THREAD, meta(), attached=True)
                for item in compress(items, mask):
                    state.apply({"method": "item/completed", "params": {"turnId": "one", "item": item}})
                page = {"data": [{"id": "one", "items": items}]}
                state.hydrate(page)
                state.hydrate(page)
                state.remember_async_item(items[2])
                state.remember_async_item(response("Follow-up", "extra"))
                self.assertEqual(
                    [req.item_id for req in state.async_pending.values()], ["first", "latest", "new"]
                )

    def test_partial_snapshot_with_ordinary_reply_keeps_question_pending(self):
        prompt, answer = question(), response("Terminal reply")
        state = ThreadState(THREAD, meta(), attached=True)
        state.hydrate({"data": [{"id": "one", "items": [prompt, answer]}]})
        for partial in ([answer], [prompt], []):
            state.hydrate({"data": [{"id": "one", "items": partial}]})
            self.assertEqual(state.summary()["pendingCount"], 1)
            self.assertTrue(state.summary()["needsAttention"])

    def test_earlier_input_replay_and_non_answers_cannot_hide_new_questions(self):
        state = ThreadState(THREAD, meta(), attached=True)

        def event(item, method="item/completed", turn="two", **timing):
            state.apply({"method": method, "params": {"turnId": turn, "item": item, **timing}})

        state.absorb_turn({"id": "one", "items": []})
        initial = response("Initial message")
        event(initial, "item/started")
        prompt = question()
        event(prompt, completedAtMs=2000)
        event(initial)
        event(response("Late from earlier turn", "old"), turn="one")
        event(response("Delayed", "earlier"), startedAtMs=1000)
        event(response("  ", "empty"))
        event({"type": "userMessage", "id": "photo", "content": [{"type": "image"}]})
        event(response("<send_user_message_question_reply>invalid", "invalid"))
        event(response("Unidentified", ""))
        event(response("Missing turn", "no-turn"), turn=None)
        self.assertTrue(state.summary()["needsAttention"])
        event(response("Any other text", "answer"), startedAtMs=3000)
        self.assertEqual(state.summary()["pendingCount"], 1)
        event(question("next"))
        event(response("Any other text", "answer"))
        self.assertEqual(state.summary()["pendingCount"], 2)

    def test_plain_message_never_confirms_an_inflight_web_answer(self):
        state = ThreadState(THREAD, meta(), attached=True)
        state.remember_async_item(question())
        request = next(iter(state.async_pending.values()))
        request.submitted = True
        request.operation_id = "synthetic"
        state.remember_async_item(response("Some text"))
        self.assertIs(state.async_pending.get(request.key), request)
        self.assertFalse(state.answered_questions)

    def test_live_and_replayed_async_question_separate_from_blocking_requests(self):
        state = ThreadState(THREAD, meta(), attached=True, active_turn="turn")
        q = question(titles=("First", "Second"))
        state.apply({"method": "item/completed", "params": {"turnId": "turn", "item": q}})
        self.assertTrue(state.summary()["needsAttention"])
        self.assertFalse(state.summary()["blockingAttention"])
        self.assertTrue(state.summary()["canSend"])
        self.assertEqual(state.pending, {})
        first, item = state.public_pending()
        self.assertNotEqual(first["key"], item["key"])
        self.assertEqual(state.summary()["pendingCount"], 2)
        self.assertEqual(item["method"], ASYNC_QUESTION)
        self.assertFalse(item["blocking"])
        self.assertFalse(item["responseDisabled"])
        req = state.async_pending[item["key"]]
        qids = [question_identity(q["id"], n) for n in range(2)]
        self.assertEqual([entry["questions"][0]["id"] for entry in (first, item)], qids)
        self.assertTrue(all(len(entry["questions"]) == 1 for entry in (first, item)))
        with self.assertRaises(ValueError):
            req.reply_text({qids[0]: ["A"]})
        with self.assertRaises(ValueError):
            req.reply_text({qids[0]: ["A"], qids[1]: ["B"]})
        # Native clients can answer individual questions; the remaining IDs
        # must remain stable and never be restored by a repeated snapshot.
        from codex_rc.async_questions import START, END
        import json

        single = START + json.dumps([{"questionItemId": qids[0], "question": "First", "answer": "A"}]) + END
        state.remember_async_item(response(single))
        self.assertEqual(state.public_pending(), [item])
        state.remember_async_item(q)
        self.assertEqual(state.public_pending(), [item])
        self.assertIs(state.async_pending[item["key"]], req)
        text = req.reply_text({qids[1]: ["Custom answer"]})
        self.assertEqual(parse_replies(text)[0]["questionItemId"], qids[1])
        self.assertEqual(display_item(response(text))["text"], "> Second\n\nCustom answer")
        state.remember_async_item(response(text))
        self.assertFalse(state.summary()["needsAttention"])
        state.remember_async_item(q)
        self.assertEqual(state.public_pending(), [])
        # Restart hydration reconstructs only unanswered questions from the actual history.
        fresh = ThreadState(THREAD, meta("idle"), attached=True)
        fresh.hydrate(
            {
                "data": [
                    {
                        "id": "turn",
                        "status": "completed",
                        "items": [q, response(single), response(text, "u2")],
                    }
                ]
            }
        )
        self.assertEqual(fresh.public_pending(), [])
        fresh.remember_async_item({"type": "agentMessage", "id": "plain", "text": "Question? A or B?"})
        self.assertEqual(fresh.public_pending(), [])

    def test_actual_blocking_flags_disable_async_reply(self):
        state = ThreadState(THREAD, meta(), active_turn="turn", attached=True)
        state.remember_async_item(question())
        state.metadata["status"]["activeFlags"] = ["waitingOnApproval"]
        self.assertTrue(state.summary()["blockingAttention"])
        self.assertTrue(state.public_pending()[0]["responseDisabled"])


class AsyncQuestionSendTests(unittest.IsolatedAsyncioTestCase):
    async def make_state(self, status):
        manager = SessionManager(frozenset({THREAD}))
        state = ThreadState(
            THREAD, meta(status), attached=True, active_turn="turn" if status == "active" else None
        )
        manager.states[THREAD] = state
        manager.connected = True
        manager.synchronized = True
        manager.on_resolved = Mock()
        manager.rpc = Mock()
        manager.rpc.call = AsyncMock()
        state.remember_async_item(question())
        return manager, state, next(iter(state.async_pending.values()))

    async def test_message_steers_without_resolving_pending_request(self):
        for flag in ("waitingOnApproval", "waitingOnUserInput"):
            manager, state, _ = await self.make_state("active")
            state.metadata["status"]["activeFlags"] = [flag]
            state.waiting_children.add("child")
            manager.rpc.call.return_value = {"thread": state.metadata}
            claim = Mock()
            await manager.send_message(THREAD, "additional context", "turn", before_send=claim)
            manager.rpc.call.await_args.kwargs["before_send"]()
            claim.assert_called_once()
            self.assertEqual(manager.rpc.call.await_args.args[0], "turn/steer")
            self.assertEqual(manager.rpc.call.await_args.args[1]["expectedTurnId"], "turn")
            self.assertTrue(state.waiting_children)
            self.assertTrue(state.async_pending)
            state.pending_uncertain = True
            with self.assertRaises(Conflict):
                await manager.send_message(THREAD, "stale", "turn")

    async def test_active_steer_and_idle_start_use_native_envelope(self):
        for status in ("active", "idle"):
            manager, state, req = await self.make_state(status)
            calls = []

            async def call(method, params, **kwargs):
                if method == "thread/read":
                    return {"thread": meta(status)}
                kwargs["before_send"]()
                calls.append((method, params))
                return (
                    {"turn": {"id": "new", "status": "inProgress", "items": []}}
                    if method == "turn/start"
                    else {}
                )

            manager.rpc.call.side_effect = call
            answers = {req.question["id"]: ["User selected"]}
            await manager.answer(THREAD, req.key, None, answers, "fixture-op")
            self.assertEqual(calls[0][0], "turn/steer" if status == "active" else "turn/start")
            self.assertEqual(calls[0][1]["threadId"], THREAD)
            if status == "active":
                self.assertEqual(calls[0][1]["expectedTurnId"], "turn")
            self.assertEqual(parse_replies(calls[0][1]["input"][0]["text"])[0]["answer"], "User selected")
            self.assertEqual(state.public_pending(), [])
            manager.on_resolved.assert_called_once_with("fixture-op")
            with self.assertRaises(Conflict):
                await manager.answer(THREAD, req.key, None, answers)

    async def test_expired_question_never_sends_and_rejection_remains_answerable(self):
        manager, state, req = await self.make_state("active")
        answers = {req.question["id"]: ["A"]}

        async def call(method, params, **kwargs):
            if method == "thread/read":
                return {"thread": meta()}
            kwargs["before_send"]()
            raise RpcError(-32600, "Fixture conflict")

        manager.rpc.call.side_effect = call
        with self.assertRaises(RpcError):
            await manager.answer(THREAD, req.key, None, answers, "fixture-op")
        self.assertFalse(req.submitted)
        state.metadata["status"]["activeFlags"] = ["waitingOnApproval"]
        with self.assertRaises(Conflict):
            await manager.answer(THREAD, req.key, None, answers)
        self.assertEqual(manager.rpc.call.await_count, 2)
