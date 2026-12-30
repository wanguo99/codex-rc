"""Controls for 014's single failed assertion."""

import unittest
from increment_prefix import FIRST, verify_tap


class Prefix(unittest.TestCase):
    def test_bound_failure(self):
        note = FIRST + "\nexpected: false\nactual: true\naccess-terminal.test.mjs:93:18)\nERR_ASSERTION"
        rows = [note if i == 27 else f"ok {i} - ok" for i in range(1, 383)]
        text = "\n".join(rows) + "\n# tests 382\n# pass 381\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n"
        self.assertEqual(verify_tap(text, "fe13")["failedTests"], [27])
        for before, after in (
            ("ok 3 -", "ok 2 -"),
            ("93:18", "94:18"),
            ("actual: true", "actual: false"),
            ("revoked", "logout"),
            ("pass 381", "pass 382"),
            ("not ok 27", "not ok 28"),
        ):
            with self.subTest(before=before), self.assertRaises(ValueError):
                verify_tap(text.replace(before, after), "fe13")
