"""Only allow the closed set of non-identifying migration receipts."""

import unittest

from personal_lab import EXPECTED_ROWS, safe_record


class Personal(unittest.TestCase):
    def test_copy_checks_all_ten_tables_and_session_invalidation(self):
        copy = dict(sessions=[2, 0], revision=6, rows=EXPECTED_ROWS)
        self.assertEqual(sum(safe_record("copy", copy)["rows"].values()), 16)
        for changes in [
            dict(sessions=[2, 2]),
            dict(revision=5),
            dict(user="fixture"),
            dict(rows=EXPECTED_ROWS | {"reading": 1}),
            dict(rows=EXPECTED_ROWS | {"thread_plans": True}),
        ]:
            with self.subTest(change=changes), self.assertRaises(ValueError):
                safe_record("copy", copy | changes)

    def test_interrupted_run_requires_isolated_retry(self):
        data = dict(stagingLeft=2, freshDestinationIsolated=True)
        self.assertEqual(safe_record("interrupt", data), data)
        for wrong in ({"stagingLeft": -1}, {"path": "private"}, {"freshDestinationIsolated": False}):
            with self.assertRaises(ValueError):
                safe_record("interrupt", data | wrong)
        for name, body in (
            ("corrupt", {"refused": False}),
            ("future", {"refused": 1}),
            ("unknown", {"refused": True}),
        ):
            with self.assertRaises(ValueError):
                safe_record(name, body)


if __name__ == "__main__":
    unittest.main()
