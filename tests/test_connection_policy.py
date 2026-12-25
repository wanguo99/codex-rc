from types import SimpleNamespace
from unittest import TestCase

from codex_rc.central.connection_attempts import MANUAL_DISCONNECT, VERIFIED_TRANSPORT_LOST
from codex_rc.central.connection_policy import RecoveryPlan, at_capacity, connection_phase, recovery_decision
from codex_rc.central.runtime import RECOVERY_OFFSETS


class PolicyTests(TestCase):
    def test_absolute_deadlines(self):
        plan = RecoveryPlan(None, "revision", None, RECOVERY_OFFSETS)
        for now, expected in zip((0, 7, 8, 22, 31), (3, 0, 7, 8, 29), strict=True):
            delay, plan = plan.next_attempt(now)
            self.assertEqual(delay, expected)
        self.assertFalse(plan.deadlines)

    def test_recovery_uses_one_clock_for_bounded_and_extended_plans(self):
        def decide(plan, seconds, *, online=True, retryable=True):
            return recovery_decision(
                VERIFIED_TRANSPORT_LOST,
                retryable=retryable,
                online=online,
                verified_since=100 if online else 0,
                lost_at=100 + seconds,
                plan=plan,
            )

        continuing = RecoveryPlan(None, "revision", None, (135,))
        exhausted = RecoveryPlan(None, "revision", None, ())
        extended = RecoveryPlan(None, "revision", None, (), generation="original")
        self.assertIs(decide(continuing, 29.99).plan, continuing)
        self.assertIs(decide(extended, 29.99).plan, extended)
        self.assertTrue(decide(extended, 29.99).retry)
        stopped = decide(exhausted, 29.99)
        self.assertFalse(stopped.retry)
        self.assertEqual(stopped.error, "codex_recovery_exhausted")
        for plan in (continuing, exhausted, extended):
            stable = decide(plan, 30)
            self.assertTrue(stable.stable)
            self.assertTrue(stable.retry)
            self.assertIsNone(stable.plan)
            self.assertFalse(decide(plan, 30, retryable=False).retry)
        self.assertFalse(decide(None, 30, online=False).retry)
        self.assertFalse(decide(exhausted, 30, online=False).retry)
        self.assertTrue(decide(continuing, 30, online=False).retry)
        self.assertTrue(decide(extended, 30, online=False).retry)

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
