"""Python reference only. F16-070 same-id fields during reattachment, not an HTTP contract."""

import json
import unittest

from codex_rc.domain import ThreadState


def entry(key, *, live=False, facts=False):
    prompt = dict(id="same", type="userMessage", content=[dict(type="text", text="fixture")])
    reply = dict(id="a", type="agentMessage", text="短答")
    if facts:
        prompt.update(clientId="test-client", startedAtMs=2000)
        reply.update(completedAtMs=2400)
    return dict(id=key, status="inProgress" if live else "completed", items=[prompt, reply])


class SnapshotFacts(unittest.TestCase):
    def check_usage(self, state):
        exact = len(json.dumps(state.turns, ensure_ascii=False, separators=(",", ":")).encode())
        self.assertEqual(state._usage.size, exact)
        self.assertEqual(state._usage.count, sum(len(t["items"]) for t in state.turns.values()))

    def test_cache_rebuild_keeps_only_matching_facts(self):
        state = ThreadState("thread", {"id": "thread"})
        ident = 'active\n"🙂'
        state.hydrate(dict(data=[entry(ident, live=True, facts=True), entry("removed", facts=True)]))
        state.apply(
            dict(
                method="model/rerouted", params=dict(threadId=state.id, turnId=ident, toModel="fixture-model")
            )
        )
        state.quota_failure_turn = "removed"
        state.retry_progress = "1/3"
        self.check_usage(state)
        state.hydrate(dict(data=[entry(ident, live=True), entry("unrelated")]))
        self.check_usage(state)
        self.assertEqual(list(state.turns), ["unrelated", ident])
        live = state.turns[ident]
        self.assertEqual(live["actualModel"], "fixture-model")
        self.assertEqual(state.rerouted_model, "fixture-model")
        self.assertIsNone(state.quota_failure_turn)
        self.assertIsNone(state.retry_progress)
        prompt, reply = live["items"]
        self.assertEqual(
            (prompt["clientId"], prompt["startedAtMs"], reply["completedAtMs"]), ("test-client", 2000, 2400)
        )
        other = state.turns["unrelated"]
        self.assertNotIn("actualModel", other)
        for i in other["items"]:
            self.assertFalse({"clientId", "startedAtMs", "completedAtMs"} & i.keys())
        state.hydrate(dict(data=[entry("new", live=True), entry(ident)]))
        self.check_usage(state)
        self.assertEqual(state.turns[ident]["actualModel"], "fixture-model")
        self.assertIsNone(state.rerouted_model)
        state.hydrate({"data": []})
        self.check_usage(state)
        self.assertFalse(state.turns)
        self.assertIsNone(state.active_turn)


if __name__ == "__main__":
    unittest.main()
