"""Failure cases for evidence attribution, independent of any private run directory."""

from collections import Counter
from copy import deepcopy
import unittest

from check_ledger import check_archive, read_rows
from matrix import PROGRESS, index, matrix
from review_ledger import basis, observed_on, validate_progress


class ObservationTests(unittest.TestCase):
    def test_rust_prerequisite_is_not_a_direct_observation(self):
        item = {"pairs": {"python": {"py": ["chromium"]}}, "rustPrerequisite": {"id": "blocked"}}
        self.assertTrue(observed_on(item, "python"))
        self.assertTrue(observed_on(item, "rust-prerequisite"))
        self.assertFalse(observed_on(item, "both"))
        self.assertFalse(observed_on(item, "rust"))

    def test_observation_is_independent_of_verdict(self):
        item = {"pairs": {"python": {}, "rust": {}}, "status": "存在功能差距"}
        self.assertTrue(observed_on(item, "both"))
        self.assertTrue(observed_on(item, "rust"))
        self.assertFalse(observed_on(item, "rust-prerequisite"))
        self.assertFalse(observed_on({}, "python"))
        self.assertTrue(observed_on({}, None))


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = index(matrix())
        cls.progress = index(read_rows(PROGRESS))

    def modified(self, key):
        changed = self.progress.copy()
        changed[key] = deepcopy(changed[key])
        return changed

    def first(self, progress):
        return check_archive("FE1", PROGRESS.with_name("frontend-fe1.jsonl"), self.rows, progress)

    def test_early_rust_supplement_does_not_double_count(self):
        self.assertEqual(sum(self.first(self.progress).values()), 310)

    def test_early_missing_alias_is_not_a_success(self):
        changed = self.modified("W01-003")
        next(u for u in changed["W01-003"]["updates"] if u["evidence"]["stage"] == "FE1.7-Rust")["status"] = (
            "已验证通过"
        )
        with self.assertRaisesRegex(ValueError, "False FE1 success"):
            self.first(changed)

    def test_second_build_is_not_the_first_rust_result(self):
        changed = self.modified("W01-001")
        rust = next(u for u in changed["W01-001"]["updates"] if u["evidence"]["stage"] == "FE1.7-Rust")
        rust["evidence"]["references"][-1] = "frontend-fe1-rust.jsonl:6"
        with self.assertRaisesRegex(ValueError, "Wrong FE1 Rust reference"):
            self.first(changed)

    def test_baseline_anchor_must_name_same_interaction(self):
        changed = self.modified("W22-013")
        changed["W22-013"]["updates"][0]["evidence"]["references"][0] = "frontend-baseline.jsonl:19"
        with self.assertRaisesRegex(ValueError, "Wrong baseline reference"):
            validate_progress(self.rows, changed)

    def test_replaced_interaction_cannot_follow_another_retired_id(self):
        changed = self.modified("W19-346")
        changed["W19-346"]["acceptance"]["follow"] = ["W19-521"]
        with self.assertRaisesRegex(ValueError, "Invalid replacement"):
            validate_progress(self.rows, changed)

    def test_shared_assertion_wait_and_related_service_are_insufficient(self):
        case = {"checks": {"V123": {}, "replacement:V123": {}, "condition": {}}, "relatedPython": ["Y012"]}
        with self.assertRaisesRegex(ValueError, "No independent assertion"):
            basis("W01-001", case, {}, Counter(V123=2, condition=1))
        self.assertEqual(basis("W01-001", case, {"W01-001": "probe"}, Counter()), "三内核补充分支")


if __name__ == "__main__":
    unittest.main()
