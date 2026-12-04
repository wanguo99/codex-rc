from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from codex_rc.async_questions import ASYNC_QUESTION, parse_replies, question_identity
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
    def test_live_and_replayed_async_question_separate_from_blocking_requests(self):
        state = ThreadState(THREAD, meta(), attached=True, active_turn="turn")
        q = question(titles=("First", "Second"))
        state.apply({"method": "item/completed", "params": {"turnId": "turn", "item": q}})
        self.assertTrue(state.summary()["needsAttention"])
        self.assertFalse(state.summary()["blockingAttention"])
        self.assertTrue(state.summary()["canSend"])
        self.assertEqual(state.pending, {})
        item = state.public_pending()[0]
        self.assertEqual(item["method"], ASYNC_QUESTION)
        self.assertFalse(item["blocking"])
        self.assertFalse(item["responseDisabled"])
        req = state.async_pending[item["key"]]
        qids = [question_identity(q["id"], n) for n in range(2)]
        self.assertEqual([q["id"] for q in req.questions], qids)
        # Native clients can answer individual questions; the remaining IDs
        # must remain stable and never be restored by a repeated snapshot.
        from codex_rc.async_questions import START, END
        import json

        single = START + json.dumps([{"questionItemId": qids[0], "question": "First", "answer": "A"}]) + END
        state.remember_async_item(response(single))
        self.assertEqual([q["id"] for q in req.questions], [qids[1]])
        state.remember_async_item(q)
        self.assertEqual([q["id"] for q in req.questions], [qids[1]])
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
        manager = SessionManager(Path("/unused"), frozenset({THREAD}))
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
            answers = {req.questions[0]["id"]: ["User selected"]}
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
        answers = {req.questions[0]["id"]: ["A"]}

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
