"""A label is partial evidence for its exact ID, group and candidate only."""

import unittest

import coverage_018 as coverage


class Attribution(unittest.TestCase):
    def test_unverified_or_failed_execution_cannot_add_hits(self):
        row = dict(state="passed", checks=["W01-001", "W01-001.first", "F02-001.gap", "FE3.W01-002"], exit=0)
        known = {"W01-001", "F02-001"}
        self.assertEqual(coverage.tags(row, known), {"W01-001"})
        for key in ("verified", "passed", "assets", "basePassed"):
            with self.assertRaises(ValueError):
                coverage.tags(dict(row, **{key: False}), known)
        for state in ("failed", "extra-check-failed", "not-run", "no-report"):
            self.assertFalse(coverage.tags(dict(row, state=state), known))
        with self.assertRaises(ValueError):
            coverage.tags(row, set())

    def test_duplicate_attempt(self):
        with self.assertRaisesRegex(ValueError, "Repeated input"):
            coverage.render(["priority-A", "priority-A"])

    def test_trace_and_node_exit_required(self):
        base = dict(state="passed", assets=True, passed=True, basePassed=True, traceSha256="b" * 64)
        coverage.verify_receipt("view-attachments", base)
        for key in ("assets", "passed", "basePassed"):
            with self.assertRaises(ValueError):
                coverage.verify_receipt("upload-C", {k: v for k, v in base.items() if k != key})
        for code in (None, True, 1, False):
            with self.assertRaises(ValueError):
                coverage.verify_receipt("upload-paths-D", dict(base, logSha256="c" * 64, nodeExit=code))
            with self.assertRaises(ValueError):
                coverage.verify_receipt(
                    "paging/paired", dict(base, trace="b" * 64, raw="c" * 64, nodeExit=code)
                )

    def test_published_index(self):
        for version, sources in {"018": coverage.BASE, **coverage.INCREMENTS}.items():
            for name, text in coverage.render(sources, version).items():
                self.assertEqual((coverage.ROOT / "docs/comparison" / version / name).read_text(), text)
