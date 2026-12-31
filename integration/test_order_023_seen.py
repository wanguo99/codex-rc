"""Reject stale traces and distinguish skipped INT-049 cases from product failures."""

import unittest

import order_023_seen as driver
import order_023_seen_results as archive


class Seen(unittest.TestCase):
    def setUp(self):
        names = (
            "Python saved",
            "Rust saved",
            "Python newer",
            "Rust newer",
            "Python removed",
            "Rust removed",
            "Python failed",
            "Rust failed",
        )
        self.lines = [line for name in names for line in (name, "PASS " + name)]

    def test_only_complete_unmodified_suite(self):
        for suites in ((), ("order",), ("order_seen", "order"), ("order_seen", "order_seen")):
            with self.assertRaises(ValueError):
                driver.reviewed(suites)

    def test_complete_success_requires_both_services(self):
        lines = self.lines + ["PASS: 8 v2 HTTP operations validated against the reference route models"]
        self.assertEqual([row["state"] for row in archive.markers(lines, 0, 8)], ["passed"] * 8)
        with self.assertRaises(ValueError):
            archive.markers(lines, 0, 7)
        for invalid in (
            lines[:-1],
            lines[:-3] + lines[-1:],
            lines[:2] + lines,
            lines[2:4] + lines[:2] + lines[4:],
            lines[:13] + ["PASS Rust failed"] + lines[14:],
            lines[:-1] + ["PASS: 0 v2 HTTP operations validated against the reference route models"],
        ):
            with self.assertRaises(ValueError):
                archive.markers(invalid, 0, 8)

    def test_require_matching_order_samples_and_rejected_removed_target(self):
        samples = []
        for side in ("python", "rust"):
            samples.extend([[route, side, "checked", 200] for route in ("H073", "H074", "H114")])
            samples.append(["H073", side, "rejected", 404])
        self.assertEqual(archive.checked_operations(samples), 3)
        for invalid in (samples[:-1], samples[2:], samples + [["H052", "rust", "checked", 200]]):
            with self.assertRaises(ValueError):
                archive.checked_operations(invalid)

    def test_failure_of_python_conflict_does_not_count_rust(self):
        failed = self.lines[:13] + ["stack trace omitted"]
        rows = archive.markers(failed, 1)
        self.assertEqual(rows[6], dict(case="failed", service="Python", state="failed"))
        self.assertEqual(rows[7], dict(case="failed", service="Rust", state="not-run"))
        self.assertEqual([row["state"] for row in archive.markers([], 1)], ["not-run"] * 8)
        with self.assertRaises(ValueError):
            archive.markers(failed + ["PASS Rust failed"], 1)
        with self.assertRaises(ValueError):
            archive.markers(failed, 0)
