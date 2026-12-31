"""Keep the legacy counterexample distinct from an incomplete or forged TAP result."""

import unittest

from reading_020 import NAMES, decode


class ReadingChecks(unittest.TestCase):
    def setUp(self):
        self.log = "\n".join(
            [f"ok {i} - {name}" for i, name in enumerate(NAMES, 1)]
            + ["1..14", "# tests 14", "# pass 14", "# fail 0", "# cancelled 0", "# skipped 0", "# todo 0"]
        )

    def test_old_failure_requires_nonzero_exit(self):
        self.assertEqual(decode(self.log, 0)["pass"], 14)
        log = (
            self.log.replace("ok 9 -", "not ok 9 -").replace("pass 14", "pass 13").replace("fail 0", "fail 1")
        )
        self.assertEqual(decode(log, 1)["failedTests"], [9])
        with self.assertRaises(ValueError):
            decode(log, 0)

    def test_changed_title_duplicate_truncated_or_skipped(self):
        for wrong in (
            self.log.replace(NAMES[1], NAMES[0]),
            self.log + "\n# pass 14",
            self.log.replace("ok 1 -", "ok 2 -"),
            self.log.rsplit("\n", 1)[0],
            self.log.replace("pass 14", "pass 13").replace("skipped 0", "skipped 1"),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                decode(wrong, 0)
