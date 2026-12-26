import json
import unittest
from unittest.mock import patch

from codex_rc import domain
from codex_rc.async_questions import END, START
from codex_rc.domain import MAX_THREAD_BYTES, MAX_THREAD_ITEMS, MAX_TURN_ITEMS, ThreadState, has_activity


def encoded(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def reply(ident, text):
    return {"id": ident, "type": "agentMessage", "text": text}


class HistoryCacheTests(unittest.TestCase):
    def setUp(self):
        self.state = ThreadState("thread", {"id": "thread"})

    def check_usage(self):
        turns = self.state.turns
        self.assertEqual(self.state._usage.size, encoded(turns))
        self.assertEqual(self.state._usage.count, sum(len(turn["items"]) for turn in turns.values()))
        self.assertLessEqual(encoded(turns), domain.MAX_THREAD_BYTES)

    def test_small_turns_are_not_limited_to_24_and_partial_history_keeps_activity(self):
        data = [
            {"id": str(i), "status": "completed", "items": [reply("r", "短答")]} for i in reversed(range(80))
        ]
        data[0]["truncatedItems"] = True
        self.state.hydrate({"data": data})
        self.assertEqual(list(self.state.turns), [str(i) for i in range(80)])
        self.assertTrue(has_activity(self.state.turns["79"]))
        self.assertFalse(has_activity(self.state.turns["78"]))
        self.check_usage()

    def test_empty_turns_include_escaped_keys_and_structure_at_exact_boundary(self):
        turns = {
            key: {"id": key, "status": "completed", "items": [], "startedAt": 123}
            for key in ('a"b', "汉字", "🙂")
        }
        with patch.object(domain, "MAX_THREAD_BYTES", encoded(turns)):
            for turn in turns.values():
                self.state.absorb_turn(turn)
            self.assertEqual(self.state.turns, turns)
            self.check_usage()
        with patch.object(domain, "MAX_THREAD_BYTES", encoded(turns) - 1):
            self.state.prune()
            self.assertEqual(list(self.state.turns), ["汉字", "🙂"])
            self.check_usage()

    def test_large_output_evicts_by_encoded_bytes_and_preserves_latest_anchor(self):
        text = '汉🙂"\n' * 7500
        self.state.absorb_turn(
            {
                "id": "large",
                "status": "completed",
                "items": [
                    {"id": str(i), "type": "commandExecution", "command": "fixture", "aggregatedOutput": text}
                    for i in range(32)
                ],
            }
        )
        turn = self.state.turns["large"]
        self.assertTrue(turn["truncatedItems"])
        first = int(turn["items"][0]["id"])
        self.assertGreater(first, 0)
        self.assertEqual([i["id"] for i in turn["items"]], [str(i) for i in range(first, 32)])
        self.assertEqual(turn["items"][-1]["output"], text)
        self.assertGreater(encoded(self.state.turns) + encoded(turn["items"][0]), MAX_THREAD_BYTES)
        self.check_usage()

    def test_deferred_command_output_is_distinct_from_confirmed_empty_output(self):
        command = {"type": "commandExecution", "command": "fixture", "status": "completed"}
        self.state.absorb_turn(
            {
                "id": "turn",
                "items": [
                    {**command, "id": "deferred", "outputDeferred": True},
                    {**command, "id": "empty", "aggregatedOutput": ""},
                ],
            }
        )
        deferred, empty = self.state.turns["turn"]["items"]
        self.assertTrue(deferred["truncatedOutput"])
        self.assertTrue(deferred["truncated"])
        self.assertEqual(empty["output"], "")
        self.assertNotIn("truncatedOutput", empty)
        self.assertNotIn("truncated", empty)
        self.check_usage()

    def test_later_delta_does_not_bridge_omitted_text(self):
        def delta(text):
            self.state.apply(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"turnId": "turn", "itemId": "reply", "delta": text},
                }
            )
            self.check_usage()
            return self.state.turns["turn"]["items"][0]

        with patch.object(domain, "MAX_THREAD_BYTES", 700):
            before = delta("汉字" * 1000)
            self.assertTrue(before["truncatedText"])
            self.assertEqual(before["id"], "reply")
            self.assertTrue(before["text"])
            after = delta("later")
            self.assertEqual(after["text"], before["text"])
            self.assertNotEqual(after["contentVersion"], before["contentVersion"])

    def test_latest_active_and_pending_survive_together_without_changing_approval(self):
        state = self.state
        command = "fixture " + "汉" * 500
        state.absorb_turn(
            {
                "id": "pending",
                "status": "completed",
                "items": [
                    {"id": "p", "type": "commandExecution", "command": command, "cwd": "/fixture"},
                    reply("other", "ordinary"),
                    reply("tail", "last"),
                ],
            }
        )
        state.record_request(
            {
                "method": "item/commandExecution/requestApproval",
                "id": 1,
                "params": {"threadId": "thread", "turnId": "pending", "itemId": "p"},
            }
        )
        state.absorb_turn({"id": "old", "status": "completed", "items": []})
        state.absorb_turn({"id": "active", "status": "inProgress", "items": [reply("a", "working")]})
        with patch.object(domain, "MAX_THREAD_BYTES", 1100):
            state.absorb_turn({"id": "new", "status": "completed", "items": [reply("n", "latest")]})
            self.assertEqual(list(state.turns), ["pending", "active", "new"])
            self.assertEqual(state.active_turn, "active")
            shown = state.turns["pending"]["items"]
            self.assertEqual([i["id"] for i in shown], ["p", "tail"])
            self.assertTrue(shown[0]["truncatedText"])
            self.assertEqual(next(iter(state.pending.values())).item_context["command"], command)
            self.check_usage()

    def test_safety_caps_keep_pending_item_and_the_most_recent_entries(self):
        state = self.state
        state.record_request(
            {
                "method": "item/commandExecution/requestApproval",
                "id": 1,
                "params": {"threadId": "thread", "turnId": "first", "itemId": "0"},
            }
        )
        for index in range(MAX_TURN_ITEMS + 3):
            state.put_item("first", {"id": str(index), "type": "commandExecution", "text": "fixture"})
        first = state.turns["first"]
        self.assertEqual(len(first["items"]), MAX_TURN_ITEMS)
        self.assertEqual(first["items"][0]["id"], "0")
        self.assertEqual(first["items"][1]["id"], "4")
        for index in range(MAX_THREAD_ITEMS):
            state.put_item(str(index), reply("r", "small"))
        self.assertEqual(self.state._usage.count, MAX_THREAD_ITEMS)
        self.assertIn("first", state.turns)
        self.assertIn(str(MAX_THREAD_ITEMS - 1), state.turns)
        self.assertNotIn("0", state.turns)
        self.check_usage()

    def test_delta_only_measures_changed_item_and_refresh_preserves_timing_and_model(self):
        state = self.state
        state.absorb_turn({"id": "turn", "status": "inProgress", "items": [reply("old", "x" * 30000)]})
        state.apply({"method": "model/rerouted", "params": {"turnId": "turn", "toModel": "fixture-model"}})
        self.check_usage()
        for method, ident in [("agentMessage/delta", "reply"), ("commandExecution/outputDelta", "cmd")]:
            with patch.object(domain, "json_bytes", wraps=domain.json_bytes) as measure:
                for delta in ["ab", "汉🙂", '"\n', "🙂" * 30000]:
                    state.apply(
                        {
                            "method": "item/" + method,
                            "params": {"turnId": "turn", "itemId": ident, "delta": delta},
                        }
                    )
                    self.check_usage()
                self.assertTrue(all(call.args[0].get("id") == ident for call in measure.call_args_list))
        state.apply(
            {
                "method": "item/completed",
                "params": {"turnId": "turn", "item": reply("reply", "done"), "completedAtMs": 1234},
            }
        )
        self.check_usage()
        state.hydrate({"data": [{"id": "turn", "status": "inProgress", "items": [reply("reply", "done")]}]})
        self.assertEqual(state.turns["turn"]["items"][0]["completedAtMs"], 1234)
        self.assertEqual(state.rerouted_model, "fixture-model")
        self.check_usage()
        state.hydrate({"data": []})
        self.check_usage()

    def test_async_prompt_survives_eviction_and_native_answer_prevents_revival(self):
        state = self.state
        prompt = {**reply("q", "question"), "delivery": "async", "questions": [{"title": "Choose"}]}
        turn = {"id": "older", "status": "completed", "items": [prompt]}
        state.absorb_turn(turn)
        question = next(iter(state.async_pending.values())).question
        with patch.object(domain, "MAX_THREAD_BYTES", 1000):
            state.put_item("newer", reply("r", "x" * 800))
            self.assertNotIn("older", state.turns)
            self.assertTrue(state.summary()["needsAttention"])
            self.check_usage()
        answer = {"questionItemId": question["id"], "question": "Choose", "answer": "ok"}
        state.absorb_turn(
            {
                "id": "answer",
                "items": [
                    {
                        "id": "a",
                        "type": "userMessage",
                        "content": [{"type": "text", "text": START + json.dumps(answer) + END}],
                    }
                ],
            }
        )
        state.hydrate({"data": [turn]})
        self.assertFalse(state.async_pending)
        self.check_usage()
