from types import SimpleNamespace
from unittest import TestCase

from codex_rc.central.connection_attempts import MANUAL_DISCONNECT
from codex_rc.central.connection_policy import at_capacity, connection_phase
from codex_rc.central.runtime import RECOVERY_OFFSETS, RecoveryPlan


class PolicyTests(TestCase):
    def test_absolute_deadlines(self):
        plan = RecoveryPlan(None, "revision", None, RECOVERY_OFFSETS)
        for now, expected in zip((0, 7, 8, 22, 31), (3, 0, 7, 8, 29), strict=True):
            delay, plan = plan.next_attempt(now)
            self.assertEqual(delay, expected)
            self.assertIs(plan.after_loss(29.99), plan)
            self.assertIsNone(plan.after_loss(30))
        self.assertFalse(plan.deadlines)

    def test_pending_slots_and_owner_visibility(self):
        owner = SimpleNamespace(user_id="a", workspace_id="w")
        pending = SimpleNamespace(owner=owner, task=SimpleNamespace(done=lambda: False, cancelling=lambda: 0))
        active = dict.fromkeys(range(4), pending)
        self.assertFalse(at_capacity(active, {1: ("b", None)}))
        self.assertFalse(at_capacity(active, {1: ("a", None)}))
        active = dict.fromkeys(range(127), pending)
        self.assertFalse(at_capacity(active, {}))
        self.assertTrue(at_capacity(active, {1: ("b", None)}))
        active[127] = pending
        self.assertTrue(at_capacity(active, {}))
        active.pop(0)
        self.assertFalse(at_capacity(active, {}))
        self.assertTrue(at_capacity({}, dict.fromkeys(range(128), ("b", None))))
        self.assertEqual(connection_phase(owner, None, None, pending).public_state, "connecting")
        self.assertEqual(connection_phase(owner, MANUAL_DISCONNECT, None, pending).public_state, "offline")
        foreign = SimpleNamespace(user_id="a", workspace_id="other")
        self.assertEqual(connection_phase(foreign, None, None, pending).public_state, "offline")
