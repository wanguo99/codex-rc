"""Scope and negative controls for the independent 018 P1 replay."""

import unittest

import priority_018 as priority


class PriorityTests(unittest.TestCase):
    def test_original_scope_and_operation_variants(self):
        self.assertEqual(
            set(priority.ISSUES.values()), {"INT-001", "INT-002", "INT-004", "INT-005", "INT-034", "INT-047"}
        )
        self.assertLessEqual(priority.ISSUES.keys(), priority.paired.CASES.keys())
        variants = {k for k, v in priority.ISSUES.items() if v == "INT-005"}
        self.assertEqual(
            {priority.paired.CASES[k].split()[-1] for k in variants}, {"receipts-same", "receipts-distinct"}
        )
        self.assertEqual(priority.digest(priority.PINS), priority.PINS_SHA)

    def test_incomplete_wrong_input_or_failed_rows_do_not_pass(self):
        sample = {"checks": [{"input": "touch"}]}
        mouse = {"checks": [{"input": "mouse"}]}
        for key, expected in priority.expected().items():
            with self.subTest(case=key):
                row = dict(case=key, view="touch", checks=list(expected), passed=True)
                self.assertTrue(priority.assess(row, sample))
                self.assertFalse(priority.assess(dict(row, passed=False), sample))
                self.assertFalse(priority.assess(dict(row, checks=expected[:-1]), sample))
                self.assertFalse(priority.assess(dict(row, checks=expected[::-1]), sample))
                self.assertFalse(priority.assess(row, mouse))

    def test_timeout_requires_real_wait_check(self):
        expected = priority.expected()
        self.assertNotIn("W19-358.timeout", expected["report"])
        self.assertIn("W19-358.timeout", expected["timeout"])
        self.assertFalse(
            priority.assess(
                dict(case="timeout", checks=expected["report"], passed=True, view="desktop"),
                {"checks": [{"input": "mouse"}]},
            )
        )


if __name__ == "__main__":
    unittest.main()
