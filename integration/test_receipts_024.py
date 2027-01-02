"""The Python startup banner is part of the evidence, not arbitrary ignored output."""

import json
import unittest

import receipts_024 as checks


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.header = ["Codex RC configuration is valid.", "HTTPS certificate SHA-256: " + "a" * 64]
        self.lines = [
            'RC023 ["confirmed","confirmed","confirmed",true,200,true,"confirmed",1,2,1,0,0]',
            'RC023 ["awaiting_confirmation","awaiting_confirmation","awaiting_confirmation",true,404,false,null,1,2,1,0,0]',
            'RC023 ["unknown","unknown","unknown",true,200,true,"unknown",1,2,1,0,0]',
            "PASS: 9 v2 HTTP operations validated against the reference route models",
        ]

    def test_both_runtimes(self):
        for group in "ABCD":
            lines = self.header + self.lines if group in "AB" else self.lines
            row = checks.restart_rows("\n".join(lines).encode(), group)
            self.assertTrue(checks.conforms(checks.restart.CASE, group, row))
            for field, value in [(1, "unknown"), (3, 1), (4, 200), (5, True), (8, 3), (11, 1)]:
                changed = json.loads(json.dumps(row))
                changed[1][field] = value
                self.assertFalse(checks.conforms(checks.restart.CASE, group, changed))

    def test_extra_or_missing_output(self):
        for header in (
            [],
            self.header[:1],
            self.header + ["extra"],
            [self.header[0], "HTTPS certificate SHA-256: invalid"],
        ):
            with self.assertRaises(ValueError):
                checks.restart_rows("\n".join(header + self.lines).encode(), "A")
        with self.assertRaises(ValueError):
            checks.restart_rows("\n".join(self.header + self.lines).encode(), "D")
        with self.assertRaises(ValueError):
            checks.restart_rows("\n".join(self.lines[:-1]).encode(), "C")
