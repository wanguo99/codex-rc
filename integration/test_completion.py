"""Offline completion report invariants. Never call a provider."""

from itertools import product
import json
import unittest

from batch import ROOT
import completion as lab
from completion_results import verify, ENGINES, VIEWS


class CompletionEvidence(unittest.TestCase):
    def setUp(self):
        self.served = dict(
            publicFiles=1,
            compressedFiles={"br": 2, "gzip": 1},
            manifestSha256="a" * 64,
            compressedSha256="b" * 64,
        )
        self.raw = dict(
            engine="chromium", backend="python", checks=[{"id": i} for i in lab.CHECKS], **self.served
        )
        self.facts = "DELIVERY " + json.dumps(lab.EXPECTED)
        self.log = json.dumps(self.raw) + "\n" + self.facts
        self.entry = dict(
            engine="chromium", view="desktop", log="a" * 64, **lab.receipts(self.log, 0, "chromium", 4)
        )

    def test_duplicate_or_absent_delivery_and_extra_web_answer(self):
        for facts in ({}, {"completed": 1}, {"queued": 2}, {"posts": 2}, {"webAnswers": 1}, {"posts": True}):
            with self.subTest(facts=facts), self.assertRaisesRegex(ValueError, "Unverified"):
                record = "DELIVERY " + json.dumps(lab.EXPECTED | facts) if facts else ""
                lab.receipts(json.dumps(self.raw) + "\n" + record, 0, "chromium", 4)
        with self.assertRaisesRegex(ValueError, "Unverified"):
            lab.receipts(self.log + "\n" + self.facts, 0, "chromium", 4)

    def test_wrong_delivery_or_different_compression_is_rejected(self):
        proof = dict(frontendFiles=4)
        self.assertEqual(verify(self.entry, self.log, proof, self.served), ("chromium", "desktop"))
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            verify(self.entry, self.log, proof, self.served | dict(compressedSha256="c" * 64))
        with self.assertRaisesRegex(ValueError, "differs"):
            verify(self.entry | dict(delivery={}), self.log, proof, self.served)
        with self.assertRaisesRegex(ValueError, "Repeated"):
            verify(self.entry, self.log + "\n" + self.log, proof, self.served)

    def test_failed_run_cannot_count_as_a_delivery(self):
        row = lab.receipts(
            json.dumps(self.raw | dict(failed="private", kind="timeout", extra="not-public")),
            1,
            "chromium",
            4,
        )
        self.assertFalse(row["passed"])
        self.assertEqual(row["failure"], "unverified")
        self.assertNotIn("delivery", row)
        self.assertNotIn("private", json.dumps(row))
        self.assertNotIn("not-public", json.dumps(row))

    def test_published_delivery_matches_the_pinned_program(self):
        for number in ("001", "007"):
            root = ROOT / "docs/acceptance" / number
            matrix = json.loads((root / "matrix.json").read_bytes())
            group = matrix["groups"]["A"]
            record = json.loads((root / "completion.json").read_bytes())
            self.assertEqual(record["pins"], {k: v["commit"] for k, v in matrix["branches"].items()})
            self.assertEqual(record["batch"], matrix["batch"])
            self.assertEqual(record["group"], "A")
            self.assertEqual(record["web"], group["frontendSha256"])
            self.assertEqual(record["run"], group["run"])
            self.assertEqual(record["scope"], "python-source")
            self.assertEqual(record["tools"], lab.tools())
            tls = record["served"]
            self.assertEqual(
                tls["publicFiles"] + sum(tls["compressedFiles"].values()), group["frontendFiles"]
            )
            phases = record["attempts"]
            self.assertEqual(set(phases), {"pilot", "suite"} if number == "001" else {"suite"})
            for phase, rows in phases.items():
                keys = [(r["engine"], r["view"]) for r in rows]
                self.assertEqual(
                    keys, [("chromium", "desktop")] if phase == "pilot" else list(product(ENGINES, VIEWS))
                )
                for row in rows:
                    self.assertEqual(row["exit"], 0)
                    self.assertTrue(row["passed"] and row["assets"])
                    self.assertEqual(row["checks"], lab.CHECKS)
                    self.assertEqual(row["delivery"], lab.EXPECTED)
