"""Keep the original nav timeout, transport cuts and confirmed business gate independent."""

from hashlib import sha256
from pathlib import Path
import unittest

from decision_service_results import load
import quota_rule_023 as rule
from scripts.build.common import digest


class BusinessRead(unittest.TestCase):
    def setUp(self):
        self.result = load(rule.ARCHIVE)

    def test_original_failures_and_new_document(self):
        controls = rule.prior()
        self.assertEqual(self.result["priorCommit"], rule.BEFORE)
        self.assertEqual(self.result["controls"], controls)
        for old in controls:
            self.assertEqual(old["original10sExit"], 1)
            self.assertEqual(old["excludedAfterReload"], [164])
            self.assertEqual(old["live"], "single-retry-compatible")
            self.assertEqual(old["reconnect"], "restart-at-or-after-gate")

    def test_no_timer_reset_on_retry_or_cancellation(self):
        for retry in (None, 350, 11999):
            early = rule.classify(retry_ms=retry, next_ms=29999)
            self.assertEqual(early, "early-restart" if retry is None else "extra-dispatch")
            self.assertEqual(rule.classify(retry_ms=retry, next_ms=30000), "restart-at-or-after-gate")
        self.assertEqual(rule.classify(), "no-recovery-observed")
        self.assertEqual(rule.classify(retry_ms=12000), "outside-live-window")
        for ms in (True, -1, 0.1, "0"):
            with self.assertRaises(ValueError):
                rule.classify(next_ms=ms)
        with self.assertRaises(ValueError):
            rule.classify(retry_ms=500, next_ms=400)

    def test_frozen_browser_inputs_and_receipts(self):
        self.assertEqual(rule.status(self.result), 1)
        matrix = load(rule.original.MATRIX)
        info = matrix["groups"]["B"]
        self.assertEqual(self.result["matrix"], digest(rule.original.MATRIX))
        self.assertEqual((self.result["gateMs"], self.result["deadlineMs"]), (30000, 12000))
        generated = rule.probe.fixtures()
        checksums = {k: sha256(v).hexdigest() for k, v in generated.items()}
        self.assertEqual(len({r["attempt"] for r in self.result["doubleCut"]}), 2)
        for row in self.result["doubleCut"]:
            self.assertEqual(row["pins"], rule.batch.fixed("023"))
            self.assertEqual(row["batch"], rule.batch.ID)
            self.assertEqual(row["run"], info["run"])
            self.assertEqual(row["web"], info["frontendSha256"])
            self.assertEqual(row["runner"], digest(Path(rule.probe.__file__)))
            self.assertEqual(row["fixtures"], checksums)
            self.assertEqual(row["errors"], sha256(rule.CUT * 2).hexdigest())
            self.assertEqual((row["exit"], row["verdict"], row["ruleExit"]), (0, "extra-dispatch", 1))
            self.assertEqual(row["events"]["nativeReads"], 1)

    def test_reject_broken_scope_and_overwritten_failure(self):
        row = self.result["doubleCut"][0]
        for change in (
            {"opens": 2},
            {"closes": 1},
            {"navigations": 1},
            {"cuts": 1},
            {"held": 1},
            {"dispatches": 2},
            {"nativeReads": True},
            {"serviceReads": 1},
            {"cancelled": 1},
            {"thirdMs": 1},
            {"private": "unexpected"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                rule.evaluate(row["events"] | change)
        for rows in ([], [row], [row, row]):
            with self.assertRaises(ValueError):
                rule.status(self.result | {"doubleCut": rows})
        row["ruleExit"] = 0
        with self.assertRaises(ValueError):
            rule.status(self.result)

    def test_one_good_view_cannot_mask_the_other(self):
        rows = self.result["doubleCut"]
        for index, row in enumerate(rows):
            row["events"]["thirdMs"] = 30000
            row.update(verdict="restart-at-or-after-gate", ruleExit=0)
            self.assertEqual(rule.status(self.result), int(index == 0))
