"""Offline controls for the FE13 execution journal and separate INT-104 verdict."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from decision_service_results import load
import fe13_review as driver
import fe13_review_poll as poll
import fe13_review_results as results
from scripts.build.common import digest


class Review(unittest.TestCase):
    def setUp(self):
        self.data = load(results.REPORT)
        self.primary = self.data["primary"]["rows"]
        self.followup = self.data["followup"]["rows"]["chromium-poll"]

    def test_frozen_inputs_and_actual_counts(self):
        inputs = self.data["inputs"]
        self.assertEqual(self.data["lineage"], results.lineage(inputs))
        proof = load(results.DOC / "matrix.json")["groups"]["B"]
        self.assertEqual((inputs["dist"], inputs["run"]), (proof["frontendSha256"], proof["run"]))
        self.assertIs(inputs["backendTested"], False)
        self.assertEqual(inputs["runner"], digest(Path(driver.__file__)))
        self.assertEqual(inputs["fixture"], digest(driver.EXTRA))
        self.assertEqual(self.data["polling"]["runner"], digest(Path(poll.__file__)))
        self.assertEqual(self.data["polling"]["fixture"], digest(poll.EXTRA))
        self.assertEqual(self.data["assessor"], digest(Path(results.__file__)))
        self.assertEqual(self.data["suites"], results.SUITES)
        self.assertEqual(len({r["attempt"] for r in [*self.primary.values(), self.followup]}), 7)
        self.assertEqual((self.data["tests"], self.data["failed"], self.data["ruleExit"]), (18, 2, 1))
        for engine in driver.ENGINES:
            for suite in driver.SUITES:
                row = self.primary[engine + "-" + suite]
                self.assertEqual(row["counts"]["pass"], len(driver.SUITES[suite]))
                self.assertEqual(row["exit"], 0)
            self.assertEqual(results.controls(self.primary[engine + "-control"]["samples"]), 1)
        self.assertEqual(self.followup["counts"]["failedTests"], [1, 3])
        self.assertEqual(self.followup["exit"], 1)
        results.additional(self.followup["samples"], [1, 3])

    def test_reject_unobserved_keys_wrong_size_and_implicit_install(self):
        for i, patch in (
            (0, dict(unconsumed=[9, 10])),
            (0, dict(prevented=28)),
            (0, dict(writes=False)),
            (0, dict(small=[944, 60, 296, 210])),
            (1, dict(install=True)),
            (1, dict(beforeConsent=[True, False, 2])),
            (1, dict(distinct=2)),
            (1, dict(rejected=[False, True, True])),
            (1, dict(extra="private")),
        ):
            rows = deepcopy(self.primary["chromium-control"]["samples"])
            rows[i].update(patch)
            with self.assertRaises(ValueError):
                results.controls(rows)

    def test_no_false_recovery_or_missing_controls(self):
        for i, patch in (
            (0, dict(inFlight=[False, True, False])),
            (0, dict(sameRevision=False)),
            (1, dict(after=[False, False, True])),
            (1, dict(actions=["GET", "configure", "GET"])),
            (2, dict(waitMs=True)),
            (2, dict(waitMs=None)),
            (2, dict(unchanged=False)),
        ):
            rows = deepcopy(self.followup["samples"])
            rows[i].update(patch)
            with self.assertRaises(ValueError):
                results.additional(rows, [1, 3])
        with self.assertRaises(ValueError):
            results.additional(self.followup["samples"], [])

    def test_missing_input_and_wrong_failure_not_retyped_as_int104(self):
        lines = ["TAP version 13"]
        for n, (name, sample) in enumerate(
            zip(poll.SUITES["poll"], self.followup["samples"], strict=True), 1
        ):
            lines.append("# Subtest: " + name)
            lines.append(("ok " if n == 2 else "not ok ") + str(n) + " - " + name)
            if n != 2:
                lines += [
                    "    " + results.FAILURE,
                    "  code: 'ERR_ASSERTION'",
                    "  expected: false",
                    "  actual: true",
                ]
            lines.append("# OBS " + json.dumps(sample))
        lines += ["1..3", "# tests 3", "# pass 1", "# fail 2", "# cancelled 0", "# skipped 0", "# todo 0"]
        text = "\n".join(lines)
        self.assertEqual(results.parse("poll", text, 1)["pollExit"], 1)
        for old, new in (
            (results.FAILURE, "Timeout"),
            ("# OBS", "# missing"),
            ("1..3", "1..2"),
            ("# skipped 0", "# skipped 1"),
        ):
            with self.assertRaises(ValueError):
                results.parse("poll", text.replace(old, new, 1), 1)
        with self.assertRaises(ValueError):
            results.parse("poll", text, 0)
