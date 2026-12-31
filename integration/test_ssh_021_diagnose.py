"""Static checks for the 021 first read, cleanup rejection and negative control."""

import json
import re
import unittest

from batch import ROOT
from decision_services import fixed
import ssh_021_diagnose as driver
import ssh_021_diagnose_results as report

PUBLIC = ROOT / "docs/acceptance/021"


def cases():
    return {
        run["mode"]: run["rows"]
        for run in json.loads((PUBLIC / "ssh-diagnose.json").read_bytes())["attempts"]
    }


class DetailsEvidence(unittest.TestCase):
    def test_batch_and_reports(self):
        matrix = json.loads((PUBLIC / "matrix.json").read_bytes())
        data = json.loads((PUBLIC / "ssh-diagnose.json").read_bytes())
        self.assertEqual(data["batch"], matrix["batch"])
        self.assertEqual(data["pins"], fixed("021"))
        self.assertEqual(
            data["package"], {k: matrix["groups"]["B"][k] for k in ("run", "frontendSha256", "binarySha256")}
        )
        self.assertEqual(data["fixtures"], driver.SOURCE)
        self.assertEqual(len({r["attempt"] for r in data["attempts"]}), 5)
        self.assertEqual(
            [r["state"] for r in data["attempts"]], ["failed", "interrupted", "failed", "finished", "failed"]
        )
        rows = cases()
        self.assertEqual([r["state"] for r in rows["original"]], ["no-report", "passed"])
        self.assertEqual([r["state"] for r in rows["prepare"]], ["not-run"] * 2)
        for run in data["attempts"][2:]:
            mode = run["mode"]
            self.assertEqual(run["generated"], report.scripts(mode))
            self.assertEqual(
                [r["view"] for r in run["rows"]], ["desktop"] if mode == "abort" else report.VIEWS
            )
            for row in run["rows"]:
                report.validate(row["events"], mode, row["state"])
                if mode != "bound":
                    self.assertEqual(row["exit"], 1)
                    self.assertEqual(row["native"], {})
                    continue
                self.assertEqual(row["exit"], 0)
                self.assertTrue(row["assets"])
                self.assertEqual(row["native"], dict(auth=2, targets=1, verified=1))
                self.assertEqual(len(row["checks"]), 23)
                self.assertTrue(report.restart.assess("details", row["view"], row["checks"], row["native"]))
        self.assertEqual(rows["original"][1]["checks"], rows["bound"][1]["checks"])
        self.assertEqual(rows["abort"][0]["checks"], rows["bound"][0]["checks"][:20])

    def test_old_response_must_not_win(self):
        events = cases()["bound"][1]["events"]
        report.ordered(events, "step 2 arm", "H079 5 headers", "step 2 click", "H079 7 selected")
        for before, after in (
            ("H079 7 selected", "H079 5 selected"),
            ("H079 7 done", "H079 7 abort"),
            ("H056 6 selected", "H056 1 selected"),
        ):
            with self.subTest(before=before), self.assertRaises(ValueError):
                report.validate([after if e == before else e for e in events], "bound", "passed")

    def test_missing_node_error_must_remain_unattributed(self):
        events = cases()["observe"][0]["events"]
        for key in ("H079 5 abort", "caught body 127", "rejection closed 303"):
            with self.subTest(missing=key), self.assertRaises(ValueError):
                report.validate([e for e in events if e != key], "observe", "no-report")

    def test_recovery_cannot_replace_interrupted_request(self):
        events = cases()["abort"][0]["events"]
        with self.assertRaises(ValueError):
            report.validate(events, "abort", "passed")
        with self.assertRaises(ValueError):
            report.validate(events + ["H079 8 selected"], "abort", "failed")

    def test_untrusted_text_excluded(self):
        for data in (
            "DIAG caught body 20 extra",
            "DIAG H056 6 value",
            "DIAG step 2 click?",
            "DIAG failed script 99",
        ):
            self.assertIsNone(re.fullmatch(driver.EVENT, data))
