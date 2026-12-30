"""Controls for 014's single failed assertion."""

import unittest
from increment_prefix import FIRST, receipt_error, verify_tap


class Prefix(unittest.TestCase):
    def test_separate_browser_and_reader_errors(self):
        error = """Ran 1 test in 1s
OK
chromium PASS HTTPS simultaneous login, reload and logout
chromium PASS HTTPS WSS SSH PTY echo, reopen and server logout
AssertionError [ERR_ASSERTION]
assert.ok(preflight)
at sendRace (browser-receipts.mjs:305:12)
actual: null,
expected: true,
ERROR: test_peer_finishes_turn_after_preflight_before_dispatch
probe-browser-receipts.py", line 255, in test_peer_finishes_turn_after_preflight_before_dispatch
event = json.loads(await child.stdout.readline())
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
Ran 6 tests in 2s
FAILED (errors=1)
"""
        self.assertEqual(receipt_error(error)["tests"], 6)
        for wrong in [
            error.replace("null", "true"),
            error.replace("255", "254"),
            "ERROR: extra\n" + error,
            error.replace("assert.ok(preflight)", ""),
        ]:
            with self.assertRaises(ValueError):
                receipt_error(wrong)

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
