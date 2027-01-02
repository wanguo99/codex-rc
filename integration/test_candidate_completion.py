"""Offline checks only. Never launch a browser or interact with a live target."""

from copy import deepcopy
import unittest

import candidate_completion as lab
import candidate_completion_results as results
import completion_groups
import regenerate_check
from verify_matrix import checked


class IsolatedCompletion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = lab.reviewed()
        cls.first = checked(lab.BOOK / "regenerate-check.json")

    def rejects(self, task, entry):
        with self.assertRaises((ValueError, KeyError)):
            results.validate(task, entry)

    def test_historical_release_never_selected(self):
        old = lab.BOOK.parent / "007"
        self.assertEqual(set(lab.scripts()), set(lab.TASKS))
        for task in lab.TASKS:
            self.rejects(task, checked(old / (task + ".json")))
        self.assertNotIn(lab.NUMBER, regenerate_check.MATRICES)
        self.assertIsNot(lab.driver("completion-groups").bind, completion_groups.bind)
        self.assertNotIn(lab.NUMBER, regenerate_check.MATRICES)

    def test_plan_gap_cannot_turn_into_pass(self):
        results.validate("regenerate-check", self.first)
        for idx in (1, 2):
            row = self.first["cases"][idx]
            self.assertFalse(row["passed"])
            self.assertEqual(row["exit"], 0)
            self.assertEqual(row["reason"], "gap-reproduced")
            self.assertEqual(row["failure"], regenerate_check.GAP)
            self.assertEqual(row["states"][-2]["hint"], "ended")
            self.assertFalse(row["states"][-2]["regenerateLocked"])
            for key, value in (("passed", True), ("states", []), ("native", {}), ("browser", "1.0")):
                changed = deepcopy(self.first)
                changed["cases"][idx][key] = value
                self.rejects("regenerate-check", changed)

    def test_public_a_is_complete_and_distinct_from_group_b(self):
        data = checked(lab.BOOK / "completion.json")
        results.validate("completion", data)
        self.assertEqual(len(data["attempts"]["suite"]), 6)
        duplicate = deepcopy(data)
        duplicate["attempts"]["suite"][0] = duplicate["attempts"]["suite"][1]
        self.rejects("completion", duplicate)
        wrong = deepcopy(data)
        wrong["served"] = lab.WEB["B"]
        self.rejects("completion", wrong)
        wrong = deepcopy(data)
        wrong["attempts"]["suite"][0]["private"] = "unknown"
        self.rejects("completion", wrong)

    def test_deterministic_plan_receipts_keep_independent_times(self):
        repeat = checked(lab.BOOK / "regenerate-check-repeat.json")
        results.validate("regenerate-check", repeat)
        record = checked(lab.BOOK / "regenerate-check-runs.json")
        keys = [lab.digest(lab.BOOK / n) for n in ("regenerate-check.json", "regenerate-check-repeat.json")]
        results.verify_timeline(record, keys)
        altered = deepcopy(record)
        altered["attempts"][1]["stagedAtNs"] = altered["attempts"][0]["recordedAtNs"]
        with self.assertRaises(ValueError):
            results.verify_timeline(altered, keys)

    def test_group_bcd_keeps_python_and_rust_counts_separate(self):
        data = checked(lab.BOOK / "completion-groups.json")
        results.validate("completion-groups", data)
        self.assertEqual(set(data["attempts"]["suite"]), set(lab.groups.PROFILES))
        duplicate = deepcopy(data)
        duplicate["groups"]["C"]["run"] = duplicate["groups"]["D"]["run"]
        self.rejects("completion-groups", duplicate)
        selected = {}
        for trial in data["attempts"].values():
            for label, row in trial.items():
                if row["passed"]:
                    selected[label[0]] = label
        self.assertEqual(set(selected), set("BCD"))
        for g, label in selected.items():
            row = next(rows[label] for rows in data["attempts"].values() if rows.get(label, {}).get("passed"))
            key = "delivery" if g == "B" else "terminal"
            for field, value in [
                ("webAnswers", False),
                ("webAnswers", 1),
                ("posts" if g == "B" else "emitted", 0),
            ]:
                changed = deepcopy(row)
                changed[key][field] = value
                with self.assertRaises(ValueError):
                    results.verify_entry(label, changed)
        extra = deepcopy(data)
        extra["attempts"]["retry" + str(len(extra["attempts"]))] = data["attempts"]["suite"]
        self.rejects("completion-groups", extra)


if __name__ == "__main__":
    unittest.main()
