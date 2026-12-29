"""Verify FE13 source selection without requiring Git in a CI source export."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe11_snapshot as frozen
import fe13_inventory as review
from fe13_lab import inputs
from fe13_mapping_inventory import records
from matrix import BOOK


class FrozenInventory(unittest.TestCase):
    def test_history_survives_a_build16_merge_without_git(self):
        with patch("fe13_inventory.subprocess.check_output", side_effect=AssertionError("no Git")):
            current = review.inventory_commit(BOOK)
            original = review.previous_tables(BOOK)
            self.assertEqual(frozen.digest(original.items()), frozen.LIVE_TABLES)
            self.assertEqual(frozen.digest(review.history_tables(BOOK).items()), frozen.TABLES)
            definition = next(r for r in records("interactions/W18.jsonl") if r["id"] == "W18-565")
            self.assertIn("frontend/tests/workspace/accessible-controls.mjs:127-134", definition["checks"])
            verdict = next(r for r in records("acceptance/feature.jsonl") if r["id"] == "F24-102")
            self.assertEqual(verdict["verdict"], "仅静态核对")
            changed = review.coverage_changes(BOOK)
            self.assertIn("W18-565", changed)
            if current == review.BUILD16:
                self.assertEqual(len(changed), 103)
                source = (BOOK / "acceptance/feature.jsonl").read_bytes().splitlines()
                self.assertEqual(
                    next(r for r in map(json.loads, source) if r["id"] == "F24-102")["verdict"], "部分验证"
                )
                self.assertIn("F24-102", changed)
            else:
                self.assertEqual(current, frozen.CURRENT)
                self.assertEqual(len(changed), 82)

    def test_changed_tables_and_incomplete_exports_fail_closed(self):
        with TemporaryDirectory() as folder:
            book = Path(folder)
            (book / "baseline.json").write_text("{}\n")
            with self.assertRaisesRegex(ValueError, "inventory changes"):
                review.inventory_commit(book)
        tables = review.previous_tables(BOOK) | {"baseline.json": b"{}\n"}
        with self.assertRaisesRegex(ValueError, "BUILD-16 tables"):
            review._build16_inverse(tables)


class CandidateSelection(unittest.TestCase):
    def setUp(self):
        self.old, self.new = review.ORIGIN, review.BUILD16
        self.commit = "e" * 40
        self.projections = {}
        for digest, origin in review.BASELINES.items():
            self.projections[origin] = {
                "docs/product-inventory": "040000 tree " + digest,
                "frontend": "040000 tree " + origin,
                "backend": "040000 tree " + "b" * 40,
                "docs/api-v2.json": "100644 blob " + "a" * 40,
                "docs/events-v2.json": "100644 blob " + "c" * 40,
            }
        self.enterContext(patch.object(review, "_trees", side_effect=self.projections.__getitem__))

    def test_both_variants_are_bound_to_the_reviewed_checkout_not_head(self):
        for origin in (self.old, self.new):
            self.projections[self.commit] = self.projections[origin].copy()
            with patch("fe13_lab.revision", return_value=self.commit):
                a = inputs(self.commit, "origin")
                b = inputs(self.commit, "rust")
            self.assertEqual((a["backend"], a["frontend"]), (origin, origin))
            self.assertEqual((b["backend"], b["frontend"]), (origin, self.commit))
            self.assertEqual(a["matrix"], "013b64c14359afa1ff67cc3f2345e66a95a7ade4")

    def test_mixed_frontend_and_inventory_or_changed_contracts_are_not_a_baseline(self):
        for path in review.MAIN_INPUTS:
            bad = self.projections[self.new].copy()
            bad[path] = (
                self.projections[self.old][path]
                if path in {"frontend", "docs/product-inventory"}
                else "changed"
            )
            self.projections[self.commit] = bad
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Review main source"):
                review.checkout_inventory(self.commit)
        self.projections[self.commit] = bad | {"docs/product-inventory": "unknown"}
        with self.assertRaises(ValueError):
            review.checkout_inventory(self.commit)


if __name__ == "__main__":
    unittest.main()
