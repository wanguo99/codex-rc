"""Offline evidence checks for the A-only uncertain answer scenario."""

import json
import unittest

import answer_uncertain as lab


class AnswerEvidence(unittest.TestCase):
    def setUp(self):
        self.report = {
            "engine": "chromium",
            "backend": "python",
            "publicFiles": 1,
            "compressedFiles": {"br": 2, "gzip": 1},
            "checks": [{"id": name} for name in lab.CHECKS],
        }

    def receipt(self, facts=None, code=0, **kwargs):
        native = lab.NATIVE if facts is None else facts
        raw = "\n".join(
            ["ANSWER " + json.dumps(step) for step in native] + [json.dumps(self.report | kwargs)]
        )
        return lab.receipts(raw, code, "chromium", 4, None)

    def test_complete_run_binds_both_devices_and_all_native_barriers(self):
        result = self.receipt()
        self.assertTrue(result["passed"])
        self.assertEqual(result["checks"][-2:], ["FE3.account.scope"] * 2)
        self.assertEqual([step["steers"] for step in result["native"]], [1] * 7 + [2] * 3)
        self.assertFalse(self.receipt(backend="different")["passed"])
        self.assertFalse(self.receipt(publicFiles=10)["passed"])
        with self.assertRaisesRegex(ValueError, "Unexpected answer case"):
            lab.receipts("", 1, "chromium", 4, "other")

    def test_replay_extra_call_or_missing_retry_is_never_accepted(self):
        for step in ("repeat", "conflict", "reconnect", "review", "released", "retry", "verified"):
            actual = [dict(row) for row in lab.NATIVE]
            item = next(row for row in actual if row["step"] == step)
            item["steers"] = 3 - item["steers"]
            with self.subTest(step=step), self.assertRaisesRegex(ValueError, "native count"):
                self.receipt(actual)
        for delta in ({"steers": True}, {"value": "private"}, {"step": "untrusted"}):
            with self.subTest(delta=delta), self.assertRaisesRegex(ValueError, "native count"):
                self.receipt([lab.NATIVE[0] | delta, *lab.NATIVE[1:]])

    def test_cannot_claim_complete_with_partial_or_duplicate_receipts(self):
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.receipt(lab.NATIVE[:-1])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.receipt(checks=self.report["checks"][:-1])
        with self.assertRaisesRegex(ValueError, "Unexpected answer check"):
            self.receipt(checks=self.report["checks"][1:])
        with self.assertRaisesRegex(ValueError, "Repeated browser"):
            lab.receipts("{}\n{}", 1, "chromium", 4, None)

    def test_failure_preserves_only_reached_points_and_no_request_details(self):
        row = self.receipt(
            lab.NATIVE[:3],
            1,
            checks=self.report["checks"][:5],
            failed="private",
            kind="timeout",
            line=55,
            scope="private",
        )
        self.assertFalse(row["passed"])
        self.assertNotIn("private", json.dumps(row))
        self.assertEqual((row["line"], row["kind"], row["failure"]), (55, "timeout", "unverified"))
        self.assertEqual(row["next"], "INT.answer.reconnect")
        self.assertEqual(row["native"][-1], {"step": "conflict", "steers": 1})
        self.assertFalse(lab.receipts("", 1, "chromium", 4, None)["passed"])
        final = self.receipt(lab.NATIVE[:-1], 1)
        self.assertFalse(final["passed"])
        self.assertEqual(final["next"], "native-verification")


if __name__ == "__main__":
    unittest.main()
