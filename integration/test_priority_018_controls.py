"""Opposite-order diagnostics must keep native guards, input identity and active-turn checks."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
import priority_018_controls as controls


class ControlTests(unittest.TestCase):
    def test_reordered_observations_do_not_relax_submission_guards(self):
        pin = read_pins(controls.main.PINS)[FE]
        with TemporaryDirectory() as home:
            src = Path(home)
            fixtures = src / "scripts/frontend_acceptance"
            fixtures.mkdir(parents=True)
            for name in controls.SCRIPTS:
                (fixtures / name).write_bytes(git(ROOT, "show", pin + ":scripts/frontend_acceptance/" + name))
            controls.prepare(src, list(controls.ORIGINAL), "A")

            def read(name):
                return (fixtures / (name + "_pair.mjs")).read_text()

            plan = read("fe11_report")
            self.assertNotIn("earlyEnd.gap", plan)
            for marker in (
                "before.inputVersion === body.inputVersion",
                "receipt.operationId === body.operationId",
                "current.thread.planReportId === before.thread.planReportId",
                "!(await ended.count())",
                "count() === 4",
                "await request.isDisabled()",
                "await regenerate.isDisabled()",
                "performance.now() - start >= 60000",
            ):
                self.assertIn(marker, plan)
            self.assertEqual(
                controls.digest(fixtures / "fe11_report_pair.py"), controls.SCRIPTS["fe11_report_pair.py"]
            )
            call = read("plan_clarification")
            self.assertLess(call.index("release.resolve()"), call.index("signal('clarification')"))
            self.assertNotIn("FE8.early.before", call)
            for marker in (
                "inFlight.thread.activeTurnId === turn",
                "after.lastAgentVersion !== before.lastAgentVersion",
                "latest.inputVersion !== prior.inputVersion",
                "await wait(800)",
                "W19-777.review",
                "count() === 1",
            ):
                self.assertIn(marker, call)
            targets = read("receipt_targets")
            self.assertIn("['beta', 'alpha']", targets)
            self.assertIn("(data.operationId === peers[0].op) !== replay", targets)
            probe = read("receipt_parallel")
            for marker in (
                "await wait(2500)",
                "status.elapsed < 10000",
                "alpha.length >= 1",
                "!status.aborted",
            ):
                self.assertIn(marker, probe)
            questions = read("interaction_coalesced")
            self.assertLess(
                questions.index("await wait"), questions.index("data.complete && !data.items.length")
            )
            for marker in ("!v.items.length", "clean(a, b, 2)", "await close(a).isEnabled()", "W18-490"):
                self.assertIn(marker, questions)
            with self.assertRaises(ValueError):
                controls.prepare(src, list(controls.ORIGINAL), "A")

    def test_reordered_checks_cannot_substitute_for_historical_failures(self):
        for key in controls.ORIGINAL:
            with self.subTest(case=key):
                row = dict(case=key, checks=controls.expect(key), view="touch", passed=True)
                report = {"checks": [{"input": "touch"}]}
                self.assertTrue(controls.assess(row, report))
                self.assertFalse(controls.assess(dict(row, passed=False), report))
                self.assertFalse(controls.assess(dict(row, checks=row["checks"][:-1]), report))
        self.assertNotIn("W19-356.earlyEnd.gap", controls.expect("early-current"))
        self.assertNotIn("FE8.early.before", controls.expect("receipt-first-start"))
        self.assertNotIn("FE7-coalesced-empty", controls.expect("hold-detail"))


if __name__ == "__main__":
    unittest.main()
