"""Verify that the same user input produced two independent 022 A and 023 B observations."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest

from batch import FE, ROOT, git
from decision_service_results import load
from quota_disabled_022_results import DOC as OLD
import quota_panel_023 as panel
from receipt_023 import fixed
from scripts.build.common import digest


class SessionPanel(unittest.TestCase):
    def test_compare_only_observations(self):
        row = load(panel.OUT)
        old = load(OLD)
        control = old["attempts"]["browser"]
        proof = load(panel.DOC / "matrix.json")["groups"]["B"]
        self.assertEqual(row["pins"], fixed("023"))
        self.assertEqual((row["batch"], row["group"]), (panel.ID, "B"))
        self.assertEqual((row["run"], row["dist"]), (proof["run"], proof["frontendSha256"]))
        self.assertNotEqual(old["inputs"]["run"], row["run"])
        self.assertNotEqual(control["attempt"], row["attempt"])
        self.assertEqual(row["fixture"], control["fixture"])
        self.assertEqual(row["fixture"], digest(panel.INPUT))
        self.assertEqual(row["driver"], digest(Path(panel.__file__)))
        self.assertEqual(row["engine"], "chromium")
        self.assertIs(row["backendTested"], False)
        self.assertEqual(row["exit"], 0)
        self.assertEqual(
            row["dependencies"],
            {
                path: sha256(git(ROOT, "show", row["pins"][FE] + ":rust-frontend/" + path)).hexdigest()
                for path in panel.FILES
            },
        )
        self.assertEqual(panel.browser_cases(row["cases"]), panel.browser_cases(control["cases"]))

    def test_reject_late_clear_duplicate_checks_and_command_writes(self):
        rows = load(panel.OUT)["cases"]
        for section, changes in (
            ("checking", {"dialog": True}),
            ("duplicate", {"checks": 2}),
            ("final", {"login": False}),
        ):
            other = deepcopy(rows)
            other[0][section].update(changes)
            with self.assertRaises(ValueError):
                panel.browser_cases(other)
        with self.assertRaises(ValueError):
            panel.browser_cases([rows[0], rows[2], rows[1]])
        rows[2]["commands"] = 1
        with self.assertRaises(ValueError):
            panel.browser_cases(rows)
