"""INT-016 must be visible and verified on both real services in each independent run."""

import copy
import unittest

from batch import ROOT
from decision_service_results import load
from import_021_results import check


class ImportEvidence(unittest.TestCase):
    def setUp(self):
        directory = ROOT / "docs/acceptance/021"
        self.proofs = load(directory / "matrix.json")["groups"]
        self.data = load(directory / "import.json")

    def input(self, i):
        row = copy.deepcopy(self.data["rows"][i])
        row.update(batch=self.data["batch"], accepted=True)
        if row["group"] == "D":
            row["pair"] = row.pop("group")
        return row

    def test_two_selectors_cannot_substitute_for_each_other(self):
        self.assertEqual(len(self.data["rows"]), 4)
        for i, g in enumerate("BDBD"):
            row = self.input(i)
            self.assertEqual(row["selector"], "first" if i >= 2 else "original")
            check(row, g, self.proofs[g], i >= 2)
            with self.assertRaises(ValueError):
                check(row, g, self.proofs[g], i < 2)
            with self.assertRaises(ValueError):
                check(row, g, self.proofs["D" if g == "B" else "B"], i >= 2)

    def test_generic_hint_duplicate_or_page_error_is_never_a_pass(self):
        for g, i in [("B", 2), ("D", 3)]:
            for key, n in dict(
                fallback=1, expected=0, errors=1, reconnect=2, step=5, blocked=1, code=True
            ).items():
                row = self.input(i)
                row["observation"][key] = n
                with self.assertRaises(ValueError):
                    check(row, g, self.proofs[g], True)

    def test_automatic_authentication_before_manual_reconnect_is_rejected(self):
        row = self.input(2)
        row["summary"]["initialAuth"] = 1
        with self.assertRaises(ValueError):
            check(row, "B", self.proofs["B"], True)
