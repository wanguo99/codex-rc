"""Negative controls for a title-scoped replay. No browser or archived run needed."""

import unittest

from fe11_history_replay import ordered, tap

SAMPLE = """TAP version 13
# Subtest: initial
ok 1 - initial
# Subtest: blocked
not ok 2 - blocked
  location: (tests/sample.mjs:34:1)
1..2
# tests 2
# suites 0
# pass 1
# fail 1
# cancelled 0
# skipped 0
# todo 0
"""
RED = {"blocked": "sample.mjs:34"}


class TitleReplay(unittest.TestCase):
    def test_exact_titles_and_location(self):
        self.assertEqual(tap(SAMPLE, RED), ["initial", "blocked"])
        self.assertNotEqual(ordered(["a", "b"]), ordered(["b", "a"]))

    def test_changed_result_is_not_a_replay(self):
        for needle, changed in (
            ("# skipped 0", "# skipped 1"),
            ("# cancelled 0", "# cancelled 1"),
            ("# todo 0", "# todo 1"),
            ("# pass 1", "# pass 0"),
            ("ok 1 - initial", "ok 1 - amended"),
            ("not ok 2 - blocked", "ok 2 - blocked"),
            ("sample.mjs:34", "sample.mjs:33"),
            ("sample.mjs:34", "sample.mjs:340"),
        ):
            with self.subTest(change=changed), self.assertRaises(ValueError):
                tap(SAMPLE.replace(needle, changed), RED)
        with self.assertRaises(ValueError):
            tap(SAMPLE.replace("blocked", "initial"), {"initial": "sample.mjs:34"})
        with self.assertRaises(ValueError):
            tap("1..0\n", {})


if __name__ == "__main__":
    unittest.main()
