"""Test the branch selector in memory, including its historical permission boundary."""

from hashlib import sha256
from pathlib import Path
import unittest
from unittest.mock import patch

import current_goals as goal


# Minimal input fragments exercise the substitutions without a checkout or a service.
COMMON = {
    "task_fixture_pair.mjs": """if (!goalOK) {
  check('FE8.Rust.goal', !ids.length)
}
const goalOK = python || process.argv[1] === import.meta.dirname + '/fe11_goal_pair.mjs'
""",
    "plan_target.py": "assert tuple(self.observed) == self.sequence",
}
VERIFY = """    def verify(self, backend):
        if backend == "rust":
            self.sequence = ()
        self.verify_reads()
"""
LIMITS = {
    "goal_limits_pair.py": VERIFY
    + '        assert self.calls("thread/goal/get") == ([THREAD] if backend == "python" else [])',
    "goal_limits_pair.mjs": """if (!python) return goals(page, activate)
await signal(step)
await exact(view, text).waitFor({ timeout: 11000 })
""",
}
PREFLIGHT = {
    "goal_preflight_pair.py": VERIFY
    + """        assert self.calls("thread/goal/get") == [THREAD] * (3 if backend == "python" else 0)
        if backend == "python":
            assert not self.running and self.goal["updatedAt"] == 102""",
    "goal_preflight_pair.mjs": """const result = await goals(page, activate)
if (!python) return
await page.waitForTimeout(150)
await page.waitForTimeout(320)
""",
}


def hashes(fixtures):
    return {name: sha256(text.encode()).hexdigest() for name, text in fixtures.items()}


class GoalSelectorTests(unittest.TestCase):
    def adapt(self, group, cases, *, drift=None):
        self.writes = {}
        files = COMMON | LIMITS | PREFLIGHT | (drift or {})
        with (
            patch.multiple(goal, COMMON=hashes(COMMON), LIMITS=hashes(LIMITS), PREFLIGHT=hashes(PREFLIGHT)),
            patch.object(Path, "exists", return_value=False),
            patch.object(Path, "read_bytes", lambda path: files[path.name].encode()),
            patch.object(Path, "write_text", lambda path, text, **_: self.writes.update({path.name: text})),
        ):
            goal.select_goals(Path("synthetic"), cases, group)
        return self.writes

    def test_selection_retains_original_controls_and_unrelated_scenarios(self):
        for group in "AB":
            self.assertEqual(self.adapt(group, ["clients", *goal.GOALS]), {})
        self.assertEqual(self.adapt("C", ["clients", "goal-mode"]), {})
        self.assertTrue(goal.check_goals("clients", []))
        for group, case in (("X", "goalcheck-proposal"), ("C", "goalcheck-future")):
            with self.assertRaises(ValueError):
                self.adapt(group, [case])
        self.assertFalse(goal.check_goals("goalcheck-future", []))

    def test_rust_requires_original_native_counts_sequence_and_timing(self):
        for group in "CD":
            files = self.adapt(group, ["clients", *goal.GOALS])
            self.assertEqual(files.keys(), LIMITS.keys() | PREFLIGHT.keys() | {"task_fixture_pair.mjs"})
            for stem, count in (("goal_limits_pair", ""), ("goal_preflight_pair", " * 3")):
                text = files[stem + ".py"]
                self.assertNotIn("self.sequence =", text)
                self.assertIn('assert backend == "rust"', text)
                self.assertIn('assert self.calls("thread/goal/get") == [THREAD]' + count + "\n", text + "\n")
                self.assertIn("self.verify_reads()", text)
                self.assertIn("if (python) throw Error('Expected Rust')", files[stem + ".mjs"])
            self.assertIn(
                'assert not self.running and self.goal["updatedAt"] == 102', files["goal_preflight_pair.py"]
            )
            self.assertIn("timeout: 11000", files["goal_limits_pair.mjs"])
            self.assertEqual(
                files["goal_preflight_pair.mjs"].splitlines()[-2:],
                ["await page.waitForTimeout(150)", "await page.waitForTimeout(320)"],
            )
            helper = files["task_fixture_pair.mjs"]
            self.assertIn("process.argv[1] !== import.meta.dirname + '/goal_preflight_pair.mjs'", helper)
            self.assertEqual(helper.splitlines()[-1], COMMON["task_fixture_pair.mjs"].splitlines()[-1])
        self.assertEqual(self.adapt("D", ["goalcheck-manual"]).keys(), LIMITS.keys())

    def test_drift_is_rejected_before_any_write(self):
        for group in "ABCD":
            for name in ("goal_limits_pair.mjs", "goal_preflight_pair.py", "plan_target.py"):
                with self.subTest(group=group, name=name), self.assertRaises(ValueError):
                    self.adapt(group, goal.GOALS, drift={name: "changed"})
                self.assertEqual(self.writes, {})

    def test_dismissal_observation_is_independent_of_the_retention_test(self):
        for group in "AC":
            with self.assertRaisesRegex(ValueError, "Separate"):
                self.adapt(group, [goal.DISMISSED])
        for group in "BD":
            with self.assertRaisesRegex(ValueError, "Separate"):
                self.adapt(group, [goal.DISMISSED, "goalcheck-permission"])
        marker = "    const control = goalReads()\n    await page.route(api + 'targets', deny)"
        old = marker + "\n    return restore('default', 'permission')"
        observed = goal.observe_dismissal(old)
        self.assertIn("env?.manageable === false", observed)
        self.assertIn("INT.goal.dismissed", observed)
        self.assertNotIn("W19-274", observed)
        self.assertEqual(observed.count("signal('default')"), 2)
        for text in (old + old, marker, "changed"):
            with self.assertRaises(ValueError):
                goal.observe_dismissal(text)

    def test_positive_checks_are_complete_and_in_order(self):
        self.assertEqual(set(goal.GOALS) | {goal.DISMISSED}, set(goal.ASSERTIONS))
        for case, expected in goal.ASSERTIONS.items():
            ids = [*goal.PREFIX, *expected, "FE8.intents", "FE3.account.scope"]
            self.assertTrue(goal.check_goals(case, ids))
            for i in range(len(ids)):
                self.assertFalse(goal.check_goals(case, ids[:i] + ids[i + 1 :]))
            self.assertFalse(goal.check_goals(case, [*ids, "FE8.Rust.goal"]))
            self.assertFalse(goal.check_goals(case, [*ids, "BLOCKED"]))
            self.assertFalse(goal.check_goals(case, ids[::-1]))

    def test_preflight_trace_keeps_failures_and_check_order(self):
        values = [
            *goal.PREFIX,
            *goal.ASSERTIONS["goalcheck-preflight"],
            "FE8.intents",
            "FE3.account.scope",
        ]
        for case in (goal.TRACE, goal.TRANSPORT):
            with self.assertRaisesRegex(ValueError, "Separate preflight"):
                self.adapt("D", [case, "goalcheck-preflight"])
            self.assertTrue(goal.check_goals(case, values))
            self.assertFalse(goal.check_goals(case, values[:3] + ["INT.goal.trace.plan.1"]))
            self.assertFalse(goal.check_goals(case, values[1:]))
            with self.assertRaisesRegex(ValueError, "Review preflight trace"):
                goal.trace_preflight("unreviewed", transport=case == goal.TRANSPORT)

    def test_transport_observer_keeps_preflight_request_identity(self):
        text = """    let held = false,
      chosen
    await page.route(
        chosen = route.request()
        if (step === 'changed') {
        await route.fulfill({ response })
      page.waitForResponse((r) => r.request() === chosen),
      select(label),
    ])"""
        for transport in (True, False):
            result = goal.trace_preflight(text, transport=transport)
            self.assertIn("page.waitForResponse((r) => r.request() === chosen)", result)
            self.assertIn("throw error", result)
            self.assertEqual(result.count("select(label)"), 1)
            self.assertEqual("page.on('requestfailed', onFailure)" in result, transport)
            self.assertEqual("page.off('requestfailed', onFailure)" in result, transport)
            self.assertNotIn("timeout:", result)

    def test_historical_management_denial_is_distinct_from_lost_start_eligibility(self):
        ids = [
            *goal.PREFIX,
            *goal.EDITING,
            "W19-274.permission",
            "FE8.limits.restored.permission",
            "FE8.intents",
            "FE3.account.scope",
        ]
        self.assertTrue(goal.check_goals("goalcheck-permission", ids))
        self.assertFalse(goal.check_goals("goalcheck-proposal", ids))
        for other in ("W19-274", "W19-022"):
            ids[-4] = other
            self.assertFalse(goal.check_goals("goalcheck-permission", ids))
        self.assertIn("W19-274", goal.ASSERTIONS["goalcheck-proposal"])
        self.assertNotIn("W19-274.permission", goal.ASSERTIONS["goalcheck-proposal"])


if __name__ == "__main__":
    unittest.main()
