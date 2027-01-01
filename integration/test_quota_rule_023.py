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
        self.assertEqual(rule.status(self.result, first=True), 1)
        matrix = load(rule.original.MATRIX)
        info = matrix["groups"]["B"]
        self.assertEqual(self.result["matrix"], digest(rule.original.MATRIX))
        self.assertEqual((self.result["gateMs"], self.result["deadlineMs"]), (30000, 12000))
        generated = rule.probe.fixtures(first=True)
        checksums = {k: sha256(v).hexdigest() for k, v in generated.items()}
        self.assertEqual(len({r["attempt"] for r in self.result["doubleCut"]}), 2)
        for row in self.result["doubleCut"]:
            self.assertEqual(row["pins"], rule.batch.fixed("023"))
            self.assertEqual(row["batch"], rule.batch.ID)
            self.assertEqual(row["run"], info["run"])
            self.assertEqual(row["web"], info["frontendSha256"])
            self.assertEqual(row["runner"], sha256(rule.probe.initial(Path(rule.probe.__file__))).hexdigest())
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
                rule.status(self.result | {"doubleCut": rows}, first=True)
        row["ruleExit"] = 0
        with self.assertRaises(ValueError):
            rule.status(self.result, first=True)

    def test_one_good_view_cannot_mask_the_other(self):
        rows = self.result["doubleCut"]
        for index, row in enumerate(rows):
            clocks = row["events"]
            clocks.update(thirdMs=30000, networkThirdMs=30000, request3=clocks["request1"] + 30000)
            row.update(verdict="restart-at-or-after-gate", ruleExit=0)
            self.assertEqual(rule.status(self.result, first=True), int(index == 0))

    def test_optional_retry_and_timeout(self):
        for second, third, exit_code in (
            (350, 29999, 1),
            (350, 30000, 0),
            (12000, 30000, 1),
            (29999, 60000, 1),
            (30000, 30350, 0),
            (30000, 42000, 1),
            (30000, 59999, 1),
            (30000, 60000, 0),
        ):
            with self.subTest(second=second, third=third):
                events = self.result["doubleCut"][0]["events"]
                start = events["request1"]
                events.update(
                    secondMs=second,
                    thirdMs=third,
                    networkSecondMs=second,
                    networkThirdMs=third,
                    request2=start + second,
                    request3=start + third,
                )
                self.assertEqual(rule.rule_exit(rule.evaluate(events)), exit_code)

    def test_conflicting_clocks(self):
        events = self.result["doubleCut"][0]["events"]
        for field in ("thirdMs", "networkThirdMs", "request3"):
            verdict = rule.evaluate(events | {field: events["request1"] + 30000})
            self.assertEqual(verdict, "inconsistent-clocks")
            self.assertEqual(rule.rule_exit(verdict), 1)

    def test_gated_recheck_cannot_reuse_the_original(self):
        with self.assertRaises(ValueError):
            rule.status(self.result)
        gated = load(rule.batch.DOC / "quota-gated.json")
        self.assertEqual(rule.status(gated), 1)
        rows = gated["doubleCut"]
        self.assertEqual(len({r["attempt"] for r in rows + self.result["doubleCut"]}), 4)
        hashes = {k: sha256(v).hexdigest() for k, v in rule.probe.fixtures().items()}
        for row in rows:
            self.assertEqual(row["verdict"], "extra-dispatch")
            self.assertEqual(row["fixtures"], hashes)
            self.assertEqual(row["runner"], digest(Path(rule.probe.__file__)))
            for key in ("injected", "blocked", "delivered"):
                for val in (0, 2, True):
                    with self.assertRaises(ValueError):
                        rule.evaluate(row["events"] | {key: val}, gated=True)
