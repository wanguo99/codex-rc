"""The 015 reader only admits the recorded failing step after complete archived suites."""

import unittest

from browser_color_prefix import assertion, passing

TEXT = """\
> node tests/tab-sessions.mjs && node tests/theme.mjs
AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:
'light' !== 'dark'
    at assertTheme (file:///work/src/rust-frontend/tests/tab-sessions.mjs:280:12)
    at async file:///work/src/rust-frontend/tests/tab-sessions.mjs:330:3 {
  actual: 'light',
  expected: 'dark',
  operator: 'strictEqual',
}
"""
TAP = """\
ok 1 - first
ok 2 - second
# tests 2
# pass 2
# fail 0
# cancelled 0
# skipped 0
# todo 0
"""


class TestBrowserColorPrefix(unittest.TestCase):
    def test_failure(self):
        item = assertion(TEXT)
        self.assertEqual((item["field"], item["actual"], item["expected"]), ("color-scheme", "light", "dark"))

    def test_other_failures(self):
        for bad in (
            TEXT + TEXT,
            TEXT.replace("280:", "281:"),
            TEXT.replace("330:", "337:"),
            TEXT.replace("actual: 'light'", "actual: 'dark'"),
            TEXT.replace("strictEqual", "equal"),
            "\n".join(reversed(TEXT.splitlines())),
        ):
            with self.assertRaises(ValueError):
                assertion(bad)

    def test_tap(self):
        self.assertEqual(passing(TAP, 2)["pass"], 2)
        for bad, n in (
            (TAP, 3),
            (TAP.replace("ok 1", "ok 2"), 2),
            (TAP.replace("pass 2", "pass 1").replace("skipped 0", "skipped 1"), 2),
        ):
            with self.assertRaises(ValueError):
                passing(bad, n)
