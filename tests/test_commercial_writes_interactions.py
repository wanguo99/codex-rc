"""Synthetic approval versions must survive neither changed content nor scope."""

import asyncio
from time import time
from unittest.mock import patch
from uuid import uuid4

import httpx
from browser_client import AsyncBrowserClient

from codex_rc.async_questions import parse_replies, question_identity
from browser_client import COOKIE
from codex_rc.domain import QUESTION
from test_commercial_writes_receipts import WriteFixture
from test_sessions import T


class InteractionTests(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.attach()
        self.manager = self.entry.manager
        self.state = self.manager.states[T]
        self.path = self.thread + "/interactions"

    def event(self, method, params, **extra):
        self.manager.event(
            {"method": method, "params": {"threadId": T, **params}, **extra}, self.manager.last_seq + 1
        )

    def file(self, change="+fixture A"):
        item = {
            "id": "file",
            "type": "fileChange",
            "changes": [{"path": "example.py", "kind": {"type": "add"}, "diff": change}],
        }
        self.event("item/started", {"turnId": "turn", "item": item})

    def approval(self, *, with_context=True):
        if with_context:
            self.file()
        self.event(
            "item/fileChange/requestApproval",
            {"turnId": "turn", "itemId": "file", "availableDecisions": ["decline"]},
            id=7,
        )

    async def pending(self, client=None):
        response = await (client or self.a).get(self.path)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["pending"][0]

    async def request(self, **fields):
        item = await self.pending()
        self.assertRegex(item["contextVersion"], r"^[0-9a-f]{64}$")
        self.assertNotIn("sourceDigest", item)
        return self.path + "/" + item["key"] + "/responses", self.body(
            contextVersion=item["contextVersion"], **fields
        )

    async def changed(self, path, body):
        result = await self.a.post(path, json=body)
        self.before_dispatch(result, "INTERACTION_CHANGED", 409)
        self.assertFalse(self.wire.responses)
        self.assertEqual((await self.a.get(self.record_path(body))).json()["state"], "rejected")
        self.assertEqual((await self.a.post(path, json=body)).json()["state"], "rejected")
        self.assertFalse(self.wire.responses)

    async def test_diff_changed_before_admission_does_not_dispatch(self):
        self.approval()
        path, body = await self.request(choice="decline")
        self.file("+fixture B")
        changed = await self.pending()
        self.assertNotEqual(changed["contextVersion"], body["contextVersion"])
        self.assertIn("+fixture B", changed["diff"])
        await self.changed(path, body)

    async def test_same_options_and_changed_diff_at_final_send_lock(self):
        self.approval()
        path, body = await self.request(choice="decline")
        original = self.entry.rpc.respond

        async def change_at_boundary(*args, **kwargs):
            self.file("+fixture B")
            return await original(*args, **kwargs)

        with patch.object(self.entry.rpc, "respond", change_at_boundary):
            await self.changed(path, body)
        self.assertFalse((await self.pending())["submitted"])

    async def test_account_changes_after_thread_verification_without_notification(self):
        await self.manager.scan()
        self.approval()
        path, body = await self.request(choice="decline")
        original = self.entry.rpc.call

        async def switch_after_read(method, *args, **kwargs):
            result = await original(method, *args, **kwargs)
            if method == "thread/list":
                self.wire.account_id = "second-synthetic"
            return result

        with patch.object(self.entry.rpc, "call", switch_after_read):
            denied = await self.a.post(path, json=body)
        self.assertFalse(self.wire.responses)
        self.assertIn(denied.status_code, (404, 409))
        self.assertNotIn(T, denied.text)
        self.assertFalse(self.manager.connected)
        self.assertFalse(self.manager.synchronized)
        self.assertFalse(self.manager.states)
        self.assertNotIn(T, self.manager.verified)
        self.assertNotIn("fixture A", (await self.a.get(self.path)).text)
        self.assertNotIn("alpha", (await self.a.get(self.base + "/pending")).text)
        self.assertIn((await self.a.post(path, json=body)).status_code, (404, 409))
        self.assertFalse(self.wire.responses)

    async def test_queued_async_question_must_wait_for_same_turn_approval_resolution(self):
        self.approval()
        self.state.remember_async_item(
            {"type": "agentMessage", "id": "item", "delivery": "async", "questions": [{"title": "Choose"}]}
        )
        blocked = (await self.a.get(self.path)).json()["pending"][-1]
        self.assertTrue(blocked["responseDisabled"])
        self.assertRegex(blocked["contextVersion"], r"^[0-9a-f]{64}$")
        path = self.path + "/" + blocked["key"] + "/responses"
        body = self.body(
            contextVersion=blocked["contextVersion"], answers={blocked["questions"][0]["id"]: ["fixture"]}
        )
        result = await self.a.post(path, json=body)
        self.assertEqual(result.json()["state"], "rejected", result.text)
        self.assertFalse(self.calls("turn/start"))
        self.event("serverRequest/resolved", {"requestId": 7})
        ready = await self.pending()
        self.assertFalse(ready["responseDisabled"])
        self.assertEqual(ready["contextVersion"], body["contextVersion"])
        result = await self.a.post(path, json={**body, "operationId": str(uuid4())})
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual(len(self.calls("turn/start")), 1)

    async def test_changed_available_decisions_invalidate_even_retained_choice(self):
        self.approval()
        path, body = await self.request(choice="decline")
        next(iter(self.state.pending.values())).params["availableDecisions"].append("cancel")
        await self.changed(path, body)

    async def test_missing_context_requires_refresh_and_another_terminal_wins(self):
        self.approval()
        path, body = await self.request(choice="decline")
        old = {k: v for k, v in body.items() if k != "contextVersion"}
        self.before_dispatch(await self.a.post(path, json=old), "INTERACTION_VERSION_REQUIRED")
        self.assertEqual((await self.a.get(self.record_path(body))).status_code, 404)
        self.event("serverRequest/resolved", {"requestId": 7})
        expired = await self.a.post(path, json=body)
        self.assertEqual(expired.json()["state"], "rejected")
        self.assertFalse(self.wire.responses)

    async def test_invalidated_subscription_does_not_publish_an_old_version(self):
        self.approval()
        path, body = await self.request(choice="decline")
        self.manager.verified.discard(T)
        invalid = await self.a.get(self.path)
        self.assertNotIn("fixture A", invalid.text)
        self.assertNotIn(body["contextVersion"], invalid.text)
        await self.a.post(path, json=body)
        self.assertFalse(self.wire.responses)

    async def test_unverifiable_detail_is_temporary_but_missing_thread_is_not(self):
        self.approval()
        path, body = await self.request(choice="decline")
        key = path.split("/")[-2]
        missing = await self.a.get(f"{self.base}/threads/{uuid4()}/interactions")
        self.assertEqual((missing.status_code, missing.json()["code"]), (404, "HTTP_404"))
        original = self.entry.rpc.request

        async def wrong_thread(method, *args, **kwargs):
            result, barrier = await original(method, *args, **kwargs)
            if method == "thread/read":
                result = {"thread": dict(result["thread"], id="other-thread")}
            return result, barrier

        with patch.object(self.entry.rpc, "request", wrong_thread):
            self.assertEqual((await self.manager.scan())["unreadable"], 1)
            held = await self.a.get(self.path)
            self.assertEqual((held.status_code, held.json()["code"]), (503, "TARGET_READ_UNAVAILABLE"))
            for reply in (missing, held):
                for private in (key, body["contextVersion"], "fixture A"):
                    self.assertNotIn(private, reply.text)
            rejected = await self.a.post(path, json=body)
            self.assertEqual((rejected.status_code, rejected.json()["state"]), (200, "rejected"))
            self.assertFalse(self.wire.responses)
        await self.manager.scan()
        self.assertEqual((await self.pending())["key"], key)
        self.assertFalse(self.wire.responses)

    async def test_detached_detail_rejects_unrelated_native_response(self):
        self.state.attached = False
        original = self.entry.rpc.call

        async def wrong_thread(method, *args, **kwargs):
            if method == "thread/read":
                return {"thread": dict(self.state.metadata, id="other-thread")}
            return await original(method, *args, **kwargs)

        with patch.object(self.entry.rpc, "call", wrong_thread):
            held = await self.a.get(self.path)
        self.assertEqual((held.status_code, held.json()["code"]), (503, "TARGET_READ_UNAVAILABLE"))
        self.assertNotIn("other-thread", held.text)

    async def context_read_overlap(self, change):
        self.approval(with_context=False)
        original = self.entry.rpc.call
        reads = []

        async def overlap(method, *args, **kwargs):
            if method == "thread/items/read":
                reads.append(method)
                change()
                return {"data": []}
            return await original(method, *args, **kwargs)

        with patch.object(self.entry.rpc, "call", overlap):
            result = await self.a.get(self.path)
        self.assertEqual(reads, ["thread/items/read"])
        self.assertNotIn("contextVersion", result.text)
        self.assertFalse(self.wire.responses)
        return result

    async def test_scan_quarantine_during_context_recovery_is_unavailable(self):
        held = await self.context_read_overlap(lambda: self.manager._quarantine([T]))
        self.assertEqual((held.status_code, held.json()["code"]), (503, "TARGET_READ_UNAVAILABLE"))

    async def test_detach_during_context_recovery_still_reports_conflict(self):
        conflict = await self.context_read_overlap(lambda: setattr(self.state, "attached", False))
        self.assertEqual(conflict.status_code, 409)

    async def test_two_devices_each_require_their_own_version_and_only_one_answers(self):
        self.approval()
        path, body = await self.request(choice="decline")
        token = "synthetic-second-device"
        self.repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        ) as peer:
            version = (await self.pending(peer))["contextVersion"]
            self.assertNotEqual(version, body["contextVersion"])
            wrong = await peer.post(path, json={**body, "operationId": str(uuid4())})
            self.before_dispatch(wrong, "INTERACTION_CHANGED", 409)
            peer_body = self.body(contextVersion=version, choice="decline")
            results = await asyncio.gather(self.a.post(path, json=body), peer.post(path, json=peer_body))
            self.assertEqual(sum(r.json().get("state") == "awaiting_confirmation" for r in results), 1)
        self.assertEqual(self.wire.responses, [{"id": 7, "result": {"decision": "decline"}}])

    async def opposing_decisions(self, peer_first):
        self.file()
        self.event(
            "item/fileChange/requestApproval",
            {"turnId": "turn", "itemId": "file", "availableDecisions": ["accept", "decline"]},
            id=7,
        )
        path, desktop = await self.request(choice="decline")
        token = "fixture-mobile"
        self.repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        ) as peer:
            phone = self.body(contextVersion=(await self.pending(peer))["contextVersion"], choice="accept")
            winner, loser = (
                ((peer, phone), (self.a, desktop)) if peer_first else ((self.a, desktop), (peer, phone))
            )
            entered, release = asyncio.Event(), asyncio.Event()
            respond = self.entry.rpc.respond

            async def hold(*args, **kwargs):
                entered.set()
                await release.wait()
                return await respond(*args, **kwargs)

            with patch.object(self.entry.rpc, "respond", hold):
                first = asyncio.create_task(winner[0].post(path, json=winner[1]))
                try:
                    await asyncio.wait_for(entered.wait(), 3)
                    second = asyncio.create_task(loser[0].post(path, json=loser[1]))
                    await asyncio.sleep(0)
                finally:
                    release.set()
                accepted, rejected = await asyncio.gather(first, second)
            self.assertEqual(accepted.json().get("state"), "awaiting_confirmation")
            self.assertNotIn(rejected.json().get("state"), {"confirmed", "awaiting_confirmation"})
            self.assertEqual(self.wire.responses, [{"id": 7, "result": {"decision": winner[1]["choice"]}}])
            self.event("serverRequest/resolved", {"requestId": 7})
            for client in (self.a, peer):
                self.assertEqual((await client.get(self.path)).json()["pending"], [])
            self.assertEqual(len(self.wire.responses), 1)

    async def test_desktop_declines_while_phone_accepts(self):
        await self.opposing_decisions(False)

    async def test_phone_accepts_while_desktop_declines(self):
        await self.opposing_decisions(True)

    async def test_rpc_question_batch_requires_one_complete_response(self):
        questions = [{"id": qid, "header": "Fixture", "question": "Choose"} for qid in ("first", "second")]
        self.event(QUESTION, {"questions": questions}, id=18)
        path, partial = await self.request(answers={"second": ["B"]})
        self.assertEqual((await self.a.post(path, json=partial)).json()["state"], "rejected")
        self.assertFalse(self.wire.responses)
        path, complete = await self.request(answers={"second": ["B"], "first": ["A"]})
        result = await self.a.post(path, json=complete)
        self.assertEqual(result.json()["state"], "awaiting_confirmation", result.text)
        answers = {"first": {"answers": ["A"]}, "second": {"answers": ["B"]}}
        self.assertEqual(self.wire.responses, [{"id": 18, "result": {"answers": answers}}])

    async def test_question_definition_and_unknown_requests_never_reuse_answers(self):
        questions = [
            {
                "id": "q",
                "header": "Fixture",
                "question": "Choose",
                "options": [{"label": "A", "description": "first"}],
            }
        ]
        self.event(QUESTION, {"questions": questions}, id=19)
        path, body = await self.request(answers={"q": ["A"]})
        next(iter(self.state.pending.values())).params["questions"][0]["options"][0]["description"] = "second"
        await self.changed(path, body)
        self.event("serverRequest/resolved", {"requestId": 19})
        self.event("future/unknown", {}, id=20)
        unknown = await self.pending()
        self.assertIsNone(unknown["contextVersion"])
        self.assertEqual(unknown["options"], [])
        await self.a.post(
            self.path + "/" + unknown["key"] + "/responses",
            json=self.body(choice="decline", contextVersion="a" * 64),
        )
        self.assertFalse(self.wire.responses)

    async def test_only_structured_terminal_answer_retires_prompt_and_rejects_stale_response(self):
        await self.manager.scan()
        question = {
            "type": "agentMessage",
            "id": "ask",
            "delivery": "async",
            "questions": [{"title": "Choose"}],
        }
        self.event("item/completed", {"turnId": "turn", "item": question})
        item = await self.pending()
        path, body = await self.request(answers={item["questions"][0]["id"]: ["web"]})
        self.assertTrue((await self.a.get(self.base + "/pending")).json()["items"])
        answer = {"type": "userMessage", "id": "answer", "content": [{"type": "text", "text": "terminal"}]}
        self.event("item/completed", {"turnId": "turn", "item": answer})
        self.assertEqual(await self.pending(), item)
        self.assertTrue((await self.a.get(self.base + "/pending")).json()["items"])
        card = self.state.async_pending[item["key"]]
        text = card.reply_text({card.question["id"]: ["terminal"]})
        reply = {"type": "userMessage", "id": "picked", "content": [{"type": "text", "text": text}]}
        self.event("item/completed", {"turnId": "turn", "item": reply})
        self.assertEqual((await self.a.get(self.base + "/pending")).json()["items"], [])
        self.assertEqual((await self.a.get(self.path)).json()["pending"], [])
        self.assertEqual((await self.a.post(path, json=body)).json()["state"], "rejected")
        self.assertFalse(self.calls("turn/start"))
        self.assertFalse(self.calls("turn/steer"))
        self.assertFalse(self.wire.responses)

    async def test_composer_message_and_steer_are_not_async_answers(self):
        item = {
            "type": "agentMessage",
            "id": "ask",
            "delivery": "async",
            "questions": [{"title": "Choose", "options": ["A", "B"]}],
        }
        self.event("item/completed", {"turnId": "initial", "item": item})
        key = (await self.pending())["key"]
        for method, text in (("turn/start", "A"), ("turn/steer", "More instructions")):
            posted = await self.a.post(
                self.thread + "/messages", json=self.body(text=text, expectedTurnId=self.state.active_turn)
            )
            self.assertEqual(posted.json()["state"], "confirmed", posted.text)
            (call,) = self.calls(method)
            self.assertEqual(call["input"][0]["text"], text)
            message = {"type": "userMessage", "id": method, "content": call["input"]}
            self.event("item/completed", {"turnId": self.state.active_turn, "item": message})
            self.assertEqual((await self.pending())["key"], key)
            self.assertFalse(self.state.answered_questions)
        self.assertFalse(self.wire.responses)

    async def test_async_batch_accepts_one_answer_at_a_time_in_either_order(self):
        item = {
            "type": "agentMessage",
            "id": "batch",
            "delivery": "async",
            "questions": [{"title": "Choose"}, {"title": "Choose"}],
        }
        self.event("item/completed", {"turnId": "initial", "item": item})
        first, second = (await self.a.get(self.path)).json()["pending"]
        q1, q2 = (question_identity("batch", i) for i in range(2))
        self.assertNotEqual(first["contextVersion"], second["contextVersion"])
        self.assertEqual(len((await self.a.get(self.base + "/pending")).json()["items"][0]["pendingKeys"]), 2)

        async def send(card, question_id, text):
            return await self.a.post(
                self.path + "/" + card["key"] + "/responses",
                json=self.body(contextVersion=card["contextVersion"], answers={question_id: [text]}),
            )

        wrong = await send(second, q1, "wrong")
        self.assertEqual(wrong.json()["state"], "rejected", wrong.text)
        self.assertFalse(self.calls("turn/start"))
        result = await send(second, q2, "two")
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual((await send(second, q2, "again")).json()["state"], "rejected")
        self.event("item/completed", {"turnId": "initial", "item": item})
        (remaining,) = (await self.a.get(self.path)).json()["pending"]
        self.assertEqual(remaining["key"], first["key"])
        result = await send(remaining, q1, "one")
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual((await self.a.get(self.path)).json()["pending"], [])
        for method, qid, text in (("turn/start", q2, "two"), ("turn/steer", q1, "one")):
            (sent,) = self.calls(method)
            (reply,) = parse_replies(sent["input"][0]["text"])
            self.assertEqual((reply["questionItemId"], reply["answer"]), (qid, text))
        self.assertFalse(self.wire.responses)

    async def test_async_question_accepted_by_turn_does_not_wait_for_resolution(self):
        self.state.remember_async_item(
            {"type": "agentMessage", "id": "item", "delivery": "async", "questions": [{"title": "Choose"}]}
        )
        item = await self.pending()
        path, body = await self.request(answers={item["questions"][0]["id"]: ["fixture"]})
        result = await self.a.post(path, json=body)
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertFalse(self.wire.responses)

    def async_item(self, *titles):
        item = {
            "type": "agentMessage",
            "id": "dismiss-prompt",
            "delivery": "async",
            "questions": [{"title": title, "options": ["A", "B"]} for title in titles],
        }
        self.event("item/completed", {"turnId": "initial", "item": item})

    def dismissal(self, card):
        self.assertRegex(card["dismissVersion"], r"^[0-9a-f]{64}$")
        self.assertNotEqual(card["dismissVersion"], card["contextVersion"])
        return self.path + "/" + card["key"] + "/responses", self.body(
            contextVersion=card["dismissVersion"], dismiss=True
        )

    def no_native_replies(self):
        for method in ("turn/start", "turn/steer", "turn/interrupt"):
            self.assertFalse(self.calls(method))
        self.assertFalse(self.wire.responses)

    async def test_close_one_question_is_owner_visible_idempotent_and_never_answers(self):
        self.async_item("Choose", "Choose")
        first, second = (await self.a.get(self.path)).json()["pending"]
        path, body = self.dismissal(second)
        token = "synthetic-second-device"
        self.repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        ) as peer:
            wrong = await peer.post(path, json={**body, "operationId": str(uuid4())})
            self.before_dispatch(wrong, "INTERACTION_CHANGED", 409)
            result = await self.a.post(path, json=body)
            self.assertEqual(result.json()["state"], "confirmed", result.text)
            self.assertEqual((await self.a.post(path, json=body)).json(), result.json())
            self.async_item("Choose", "Choose")
            pending = (await peer.get(self.path)).json()["pending"]
            self.assertEqual([item["key"] for item in pending], [first["key"]])
            (row,) = (await peer.get(self.base + "/pending")).json()["items"]
            self.assertEqual(row["pendingKeys"], [first["key"]])
            path, body = self.dismissal(pending[0])
            self.assertEqual((await peer.post(path, json=body)).json()["state"], "confirmed")
        self.assertFalse((await self.a.get(self.path)).json()["needsAttention"])
        self.assertEqual((await self.a.get(self.base + "/pending")).json()["items"], [])
        self.assertFalse(self.state.answered_questions)
        self.no_native_replies()

    async def test_dismissal_does_not_consume_or_authorize_other_interactions(self):
        self.approval()
        self.async_item("Choose")
        approval, card = (await self.a.get(self.path)).json()["pending"]
        self.assertIsNone(approval.get("dismissVersion"))
        self.assertTrue(card["responseDisabled"])
        path, body = self.dismissal(card)
        await self.changed(
            self.path + "/" + approval["key"] + "/responses",
            self.body(contextVersion=approval["contextVersion"], dismiss=True),
        )
        self.assertEqual((await self.a.post(path, json=body)).json()["state"], "confirmed")
        self.assertEqual((await self.a.get(self.path)).json()["pending"], [approval])
        self.event("serverRequest/resolved", {"requestId": 7})
        self.event(QUESTION, {"questions": [{"id": "q", "header": "Fixture", "question": "Choose"}]}, id=18)
        blocking = await self.pending()
        self.assertIsNone(blocking.get("dismissVersion"))
        await self.changed(*await self.request(dismiss=True))
        self.assertEqual(await self.pending(), blocking)
        self.no_native_replies()

    async def test_dismissal_rejects_mixed_payloads_answer_versions_and_changed_questions(self):
        self.async_item("First")
        card = await self.pending()
        path, body = self.dismissal(card)
        answers = {card["questions"][0]["id"]: ["fixture"]}
        for fields in ({"answers": answers}, {"choice": "cancel"}, {"dismiss": 1}, {"dismiss": "true"}):
            response = await self.a.post(path, json={**body, **fields})
            self.assertEqual(response.status_code, 422, response.text)
        await self.changed(path, self.body(contextVersion=card["contextVersion"], dismiss=True))
        await self.changed(path, self.body(contextVersion=card["dismissVersion"], answers=answers))
        self.async_item("Updated")
        await self.changed(path, body)
        updated = await self.pending()
        self.assertEqual(updated["questions"][0]["question"], "Updated")
        self.assertNotEqual(updated["dismissVersion"], card["dismissVersion"])
        self.no_native_replies()

    async def test_no_answer_version_while_blocked_can_still_dismiss_only_the_async_question(self):
        self.event(QUESTION, {"questions": [{"id": "q", "header": "Fixture", "question": "Choose"}]}, id=7)
        self.async_item("Optional")
        blocking, card = (await self.a.get(self.path)).json()["pending"]
        self.assertIsNone(card["contextVersion"])
        path, body = self.dismissal(card)
        self.assertEqual((await self.a.post(path, json=body)).json()["state"], "confirmed")
        self.assertEqual((await self.a.get(self.path)).json()["pending"], [blocking])
        self.no_native_replies()

    async def test_account_changed_during_dismissal_never_stores_a_skip_for_the_new_owner(self):
        self.async_item("Choose")
        path, body = self.dismissal(await self.pending())
        call = self.entry.rpc.call

        async def switch_after_read(method, *args, **kwargs):
            result = await call(method, *args, **kwargs)
            if method == "thread/list":
                self.wire.account_id = "second-synthetic"
            return result

        store = self.runtime.thread_store
        with patch.object(self.entry.rpc, "call", switch_after_read), patch.object(store, "dismiss") as close:
            denied = await self.a.post(path, json=body)
        self.assertIn(denied.status_code, (404, 409))
        close.assert_not_called()
        self.no_native_replies()

    async def test_answer_and_dismissal_cannot_both_win(self):
        self.async_item("Choose")
        card = await self.pending()
        path, body = self.dismissal(card)
        answer = self.body(
            contextVersion=card["contextVersion"], answers={card["questions"][0]["id"]: ["fixture"]}
        )
        closed, answered = await asyncio.gather(self.a.post(path, json=body), self.a.post(path, json=answer))
        won = [r.json().get("state") == "confirmed" for r in (closed, answered)]
        self.assertEqual(sum(won), 1, (closed.text, answered.text))
        self.assertEqual(len(self.calls("turn/start")), int(won[1]))
        self.assertFalse(self.calls("turn/steer"))
        self.assertFalse(self.wire.responses)
        self.assertFalse((await self.a.get(self.path)).json()["pending"])

    async def test_mcp_tool_approval_only_offers_and_sends_explicit_native_choices(self):
        for request_id, (choice, result) in enumerate(
            [
                ("accept", {"action": "accept", "content": None}),
                ("acceptForSession", {"action": "accept", "content": None, "_meta": {"persist": "session"}}),
                ("acceptAlways", {"action": "accept", "content": None, "_meta": {"persist": "always"}}),
                (
                    "cancel",
                    {
                        "action": "cancel",
                        "content": None,
                        "_meta": {"codex_approval_cancellation_reason": "user"},
                    },
                ),
            ],
            80,
        ):
            self.event("mcpServer/elicitation/request", self.mcp_prompt(), id=request_id)
            pending = await self.pending()
            self.assertEqual(pending["options"], ["accept", "acceptForSession", "acceptAlways", "cancel"])
            self.assertIn("fixture.run_demo", pending["title"])
            self.assertIn("sample", pending["reason"])
            path, body = await self.request(choice=choice)
            count = len(self.wire.responses)
            response = await self.a.post(path, json=body)
            self.assertEqual(response.json()["state"], "awaiting_confirmation", response.text)
            self.assertEqual(self.wire.responses[count:], [{"id": request_id, "result": result}])
            self.event("serverRequest/resolved", {"requestId": request_id})

    async def test_mcp_display_fields_prefer_native_projection_and_single_persist_scope(self):
        prompt = self.mcp_prompt()
        prompt["_meta"].update(
            persist="session",
            tool_params_display=[dict(name="project", display_name="项目", value="display")],
        )
        self.event("mcpServer/elicitation/request", prompt, id=91)
        item = await self.pending()
        self.assertEqual(item["options"], ["accept", "acceptForSession", "cancel"])
        self.assertIn("项目", item["reason"])
        self.assertNotIn("sample", item["reason"])

    @staticmethod
    def mcp_prompt():
        return dict(
            mode="form",
            serverName="fixture",
            message="Allow tool?",
            requestedSchema={"type": "object", "properties": {}},
            _meta={
                "codex_approval_kind": "mcp_tool_call",
                "tool_name": "run_demo",
                "tool_params": {"project": "sample"},
                "persist": ["session", "always"],
            },
        )

    async def test_mcp_changed_params_unoffered_persistence_and_other_forms_fail_closed(self):
        prompt = self.mcp_prompt()
        prompt["_meta"].pop("persist")
        self.event("mcpServer/elicitation/request", prompt, id=90)
        self.assertEqual((await self.pending())["options"], ["accept", "cancel"])
        path, body = await self.request(choice="acceptAlways")
        await self.a.post(path, json=body)
        self.assertFalse(self.wire.responses)
        path, body = await self.request(choice="accept")
        prompt["_meta"]["tool_params"]["project"] = "changed"
        await self.changed(path, body)
        for extra in [
            {"mode": "url"},
            {"requestedSchema": {"type": "object", "properties": {"value": {}}}},
            {"_meta": {}},
            {"message": "x" * 20000},
        ]:
            self.event("mcpServer/elicitation/request", {**prompt, **extra}, id=90)
            item = await self.pending()
            self.assertIsNone(item["contextVersion"])
            self.assertEqual(item["options"], [])
        self.assertFalse(self.wire.responses)
