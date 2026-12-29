"""Failure and provenance cases for the cross-combination runner."""

import json
from pathlib import Path
import tempfile
import unittest

import evidence
from paired import CLIENTS, summarize
from scripts.build.artifacts import manifest


class Receipts(unittest.TestCase):
    def test_wrong_web_is_rejected_without_altering_either_original(self):
        with tempfile.TemporaryDirectory() as temp:
            first, second = (Path(temp).resolve() / name for name in ("A", "B"))
            for folder in (first, second):
                dist = folder / "dist"
                dist.mkdir(parents=True)
                (dist / "index.html").write_text(folder.name)
                (dist / "sw.js").write_text("void 0")
                (folder / "assets-manifest.json").write_text(json.dumps(manifest(dist)))
            evidence.swap_test(first, second)
            self.assertEqual((first / "dist/index.html").read_text(), "A")
            self.assertEqual((second / "dist/index.html").read_text(), "B")
            with self.assertRaisesRegex(ValueError, "different Web"):
                evidence.swap_test(first, first)

    def test_incomplete_or_wrong_service_never_passes(self):
        report = dict(
            engine="webkit",
            backend="rust",
            checks=[{"id": k} for k in sorted(CLIENTS)],
            publicFiles=3,
            compressedFiles=dict(br=2, gzip=2),
            browserVersion="18.5",
        )

        def test(r, code=0):
            return summarize(r, code, "webkit", "D", "clients", 7)["passed"]

        self.assertTrue(test(report))
        self.assertFalse(test(report, 1))
        for wrong in (
            dict(engine="chromium"),
            dict(backend="python"),
            dict(publicFiles=4),
            dict(failed="native"),
            dict(checks=report["checks"][:-1]),
            dict(checks=report["checks"] + [{"id": "FE7-RUST-BLOCKED-same-id"}]),
        ):
            with self.subTest(wrong=wrong):
                self.assertFalse(test(report | wrong))

    def test_competing_receipts_require_two_distinct_results_and_a_boolean_verdict(self):
        ids = ["INT.competition.scope", "INT.competition.receipts"]
        for suffix, passed in (
            ("confirmed.conflict", True),
            ("awaiting_confirmation.rejected", True),
            ("confirmed.confirmed", False),
            ("confirmed", False),
        ):
            report = dict(
                engine="chromium",
                backend="rust",
                publicFiles=3,
                checks=[{"id": k} for k in ids + ["INT.competition." + suffix]],
            )
            row = summarize(report, 0, "chromium", "C", "competition", 3)
            self.assertIs(json.loads(json.dumps(row))["passed"], passed)

    def test_no_unstructured_logs_in_export(self):
        report = dict(failed="raw exception: private text", browserVersion="another message", extra="discard")
        row = summarize(report, 1, "chromium", "B", "focus", 221)
        self.assertFalse(row["passed"])
        self.assertEqual(row["failure"], "unverified")
        self.assertNotIn("private", json.dumps(row))
        self.assertNotIn("browser", row)
        with self.assertRaisesRegex(ValueError, "identifier"):
            summarize(dict(checks=[{"id": "uncontrolled input"}]), 0, "webkit", "A", "order", 221)


if __name__ == "__main__":
    unittest.main()
