import unittest

from codex_rc.domain import ThreadState


class ThreadFactTests(unittest.TestCase):
    def test_input_and_activity_are_distinct(self):
        for status, turn, flags, ready in (
            ("idle", None, [], True),
            ("active", "turn", [], True),
            ("active", None, [], False),
            ("active", "turn", ["waitingOnApproval"], False),
            ("notLoaded", None, [], False),
            (None, None, [], False),
        ):
            with self.subTest(status=status, turn=turn, flags=flags):
                state = ThreadState(
                    "fixture",
                    {"status": {"type": status, "activeFlags": flags}, "canAcceptDirectInput": True},
                    attached=True,
                    active_turn=turn,
                )
                self.assertEqual(state.facts().direct_input_ready, ready)
                state.pending_uncertain = True
                self.assertFalse(state.facts().direct_input_ready)
                state.pending_uncertain = False
                state.stale_until = 100
                self.assertFalse(state.facts().direct_input_ready)
                self.assertTrue(state.summary()["pendingUncertain"])
                self.assertFalse(state.summary()["attached"])
