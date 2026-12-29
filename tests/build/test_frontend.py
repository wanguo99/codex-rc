import json
import unittest

from scripts.build.frontend import budget


class BudgetTests(unittest.TestCase):
    def test_profiles_do_not_accept_each_others_budget(self):
        base = {
            "cleanDist": {"actual": 1, "max": 2},
            "workspaceWithControllers": {"actual": 3, "max": 4},
            "workspace": {"actual": 2, "max": 3},
        }
        old = json.dumps(base) + "\nPASS local clean-build size budgets"
        self.assertEqual(budget(old, False)["checks"], base)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            budget(old, True)
        extra = dict(full={"workspace": 3, "workspaceWithControllers": 4}, indirect=["dep.js"])

        def report():
            return json.dumps(base | extra) + "\nPASS all clean-build size budgets"

        self.assertEqual(budget(report(), True)["indirect"], ["dep.js"])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            budget(report(), False)
        extra["full"]["workspace"] = 4
        with self.assertRaisesRegex(ValueError, "dependency"):
            budget(report(), True)

    def test_missing_or_failed_checks(self):
        with self.assertRaisesRegex(ValueError, "Missing"):
            budget("{}\nPASS local clean-build size budgets", False)
        checks = {k: {"actual": 11, "max": 10} for k in ("cleanDist", "workspaceWithControllers")}
        with self.assertRaisesRegex(ValueError, "failed"):
            budget(json.dumps(checks) + "\nPASS local clean-build size budgets", False)
