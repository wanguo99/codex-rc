"""Negative controls for positive goal flows. No changes to a source checkout."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from goal_flows import FLOWS, REQUIRED, browser, check_flows, native, select_flows


class NativeScope(unittest.TestCase):
    def test_event_sequence_and_counts_remain_mandatory(self):
        source = """class Events:
    def verify(self, backend):
        if backend == "rust":
            self.sequence = ()
        self.verify_reads()
        assert self.calls("thread/goal/get") == [THREAD] * (8 if backend == "python" else 0)
        if backend == "python":
            assert not self.running"""
        result = native("goal_events_pair", source)
        compile(result, "events", "exec")
        self.assertNotIn("self.sequence = ()", result)
        self.assertIn("[THREAD] * 8", result)
        self.assertIn("assert not self.running", result)
        self.assertIn('assert backend == "rust"', result)
        with self.assertRaises(ValueError):
            native("goal_events_pair", source.replace("(8 ", "(9 "))

    def test_no_early_exit_when_verifying_uncertain_writes(self):
        source = """class Goal:
    def verify(self, backend):
        if backend == "rust":
            self.verify_scope(backend)
            return
        (start,) = self.calls("turn/start")
        self.verify_scope(backend, [start])"""
        changed = native("goal_uncertain_pair", source)
        self.assertIn("self.require_goals = True", changed)
        self.assertNotIn("return", changed)
        self.assertIn('(start,) = self.calls("turn/start")', changed)
        self.assertIn("self.verify_scope(backend, [start])", changed)

    def test_scope_and_mixed_drivers(self):
        with TemporaryDirectory() as directory:
            src = Path(directory)
            for names in (["goalflow-manual", "goalcheck-manual"], ["goalflow-unknown"]):
                with self.assertRaises(ValueError):
                    select_flows(src, names, "B")
            (src / ".git").touch()
            with self.assertRaises(ValueError):
                select_flows(src, ["goalflow-proposal"], "C")

    def test_browser_branch_only(self):
        line = "if (!python) return goals(page, activate)"
        old = line + "\nawait originalCheck()"
        changed = browser("goal_proposal_pair", old)
        self.assertTrue(changed.endswith("await originalCheck()"))
        self.assertNotIn("return", changed)
        for other in ("if (python) return", old + "\n" + line):
            with self.assertRaises(ValueError):
                browser("goal_proposal_pair", other)

    def test_no_success_from_missing_checks_or_historical_exits(self):
        self.assertEqual(set(FLOWS), {"goalflow-" + x for x in REQUIRED})
        for k, checks in REQUIRED.items():
            scenario = "goalflow-" + k
            expected = ["FE8.thread", "FE8.H088.plan", "FE8.H088.goal", *["W19-" + x for x in checks.split()]]
            if k in {"early", "synced"}:
                expected.extend("FE8.reentry." + name for name in ("cold", "ready", "switch", "conflict"))
            end = ["FE8.intents", "FE3.account.scope"]
            self.assertTrue(check_flows(scenario, expected + end, "touch"), k)
            for removed in range(len(expected + end)):
                subset = expected + end
                subset.pop(removed)
                self.assertFalse(check_flows(scenario, subset, "touch"))
            self.assertFalse(check_flows(scenario, expected + ["FE8.Rust.goal"] + end, "desktop"))
            if k == "manual":
                self.assertFalse(check_flows(scenario, expected + end, "desktop"))
                self.assertTrue(check_flows(scenario, expected + ["W19-697", "W19-698"] + end, "desktop"))

    def test_diagnostics_cannot_report_a_missing_draft_as_success(self):
        prefix = [
            "FE8.thread",
            "FE8.H088.plan",
            "FE8.H088.goal",
            "FE8.reentry.cold",
            "FE8.reentry.ready",
            "FE8.reentry.switch",
            "W19-282.reentry",
        ]
        end = ["FE8.reentry.conflict", "FE8.intents", "FE3.account.scope"]
        normal = ["INT.goal.reentry.3.1.1.1.1.1.1.0.1.1"]
        self.assertTrue(check_flows("goalinspect-early", prefix + normal + end))
        for bad in ([], normal * 2, ["INT.goal.reentry.4.0.0.0.0.0.1.0.1.0"]):
            self.assertFalse(check_flows("goalinspect-early", prefix + bad + end))
        typed = ["INT.goal.draft.typed"]
        self.assertTrue(check_flows("goalretain-synced", prefix + typed + end))
        self.assertFalse(check_flows("goalretain-early", prefix + typed + ["INT.goal.draft.gap"] + end))
        self.assertFalse(check_flows("goalretain-synced", prefix + end))
