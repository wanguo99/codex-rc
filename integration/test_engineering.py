"""Negative controls for partial builds and independent engineering suites."""

import json
import unittest

from engineering import tap, unit
from increment import validate
from paired import summarize


class Engineering(unittest.TestCase):
    def test_counters_and_retained_skips(self):
        footer = "# tests 8\n# pass 7\n# fail 0\n# cancelled 0\n# skipped 1\n# todo 0\n"
        self.assertEqual(tap(footer)["skipped"], 1)
        for bad in (
            footer * 2,
            footer.replace("7", "8"),
            "not ok 1\n" + footer,
            footer.replace("fail 0", "fail 1").replace("skipped 1", "skipped 0"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tap(bad)

    def test_failed_tap_records_no_message(self):
        text = "not ok 2 - private\n# tests 2\n# pass 1\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n"
        report = tap(text, failed=True)
        self.assertEqual(report["failedTests"], [2])
        self.assertNotIn("private", json.dumps(report))
        with self.assertRaises(ValueError):
            tap(text)
        with self.assertRaises(ValueError):
            tap(text.replace("ok 2", "ok 3"), failed=True)

    def test_modules_are_not_files_or_aggregated_exit_status(self):
        case = dict(
            module="synthetic",
            status=True,
            exitCode=0,
            tests=7,
            skipped=1,
            idsSha256="f" * 64,
            skippedIdsSha256="0" * 64,
        )
        data = dict(discovered=7, tests=7, skipped=1, failed=[], modules=[case])
        self.assertEqual(unit(data)["skipped"], 1)
        for wrong in (
            dict(failed=["synthetic"]),
            dict(modules=[case, case]),
            dict(discovered=8),
            dict(skipped=0),
            dict(modules=[case | dict(status=False)]),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                unit(data | wrong)

    def test_partial_pair_requires_exact_provenance(self):
        b = dict(
            run="1", binarySha256="b", frontendSha256="web", frontendFiles=2, cacheKey="k", cacheHit=False
        )
        d = b | dict(run="2", binarySha256="d", cacheHit=True)
        runs = {"1", "2"}
        validate({"B": b, "D": d}, runs)
        for wrong in (
            dict(binarySha256="b"),
            dict(run="1"),
            dict(frontendSha256="stale"),
            dict(cacheHit=False),
            dict(frontendFiles=3),
            dict(cacheKey="other"),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                validate({"B": b, "D": d | wrong}, runs)
        with self.assertRaisesRegex(ValueError, "Extra"):
            validate({"B": b, "D": d}, runs | {"previous"})
        with self.assertRaisesRegex(ValueError, "affected"):
            validate({"A": b, "D": d}, runs)

    def test_confirming_a_gap_does_not_pass_the_business_test(self):
        report = dict(
            engine="chromium", backend="python", publicFiles=2, checks=[{"id": "W19-356.earlyEnd.gap"}]
        )
        row = summarize(report, 0, "chromium", "A", "early-end", 2)
        self.assertIs(json.loads(json.dumps(row))["passed"], False)
        self.assertEqual(row["failure"], "W19-356.earlyEnd.gap")
        self.assertFalse(summarize(report, 0, "chromium", "A", "report", 2)["passed"])


if __name__ == "__main__":
    unittest.main()
