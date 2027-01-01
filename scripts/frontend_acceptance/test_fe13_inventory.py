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
            if current in (review.BUILD16, review.MATRIX, review.DEVTOOL, review.RULES, review.FIXES):
                self.assertEqual(len(changed), 190 if current in (review.RULES, review.FIXES) else 103)
                source = (BOOK / "acceptance/feature.jsonl").read_bytes().splitlines()
                self.assertEqual(
                    next(r for r in map(json.loads, source) if r["id"] == "F24-102")["verdict"], "部分验证"
                )
                self.assertIn("F24-102", changed)
            else:
                self.assertEqual(current, frozen.CURRENT)
                self.assertEqual(len(changed), 82)

    def test_matrix_recovers_exact_build16_evidence_and_rejects_changed_tables(self):
        tables = {name: (BOOK / name).read_bytes() for name in frozen.names(BOOK)}
        current = review.inventory_commit(BOOK)
        if current == review.FIXES:
            path = "contracts/web.jsonl"
            with self.assertRaisesRegex(ValueError, "Different 017 fix"):
                review._fixes_inverse(tables | {path: tables[path] + b" "})
            restored = review._fixes_inverse(tables)
            self.assertEqual(frozen.digest(restored.items()), review.RULES_TABLES)
            latest, earlier = (json.loads(data[path].splitlines()[78]) for data in (tables, restored))
            self.assertEqual(latest["id"], "H079")
            self.assertNotEqual(latest["behavior"], earlier["behavior"])
            self.assertEqual(latest | {"behavior": earlier["behavior"]}, earlier)
            tables, current = restored, review.RULES
        if current == review.RULES:
            with self.assertRaisesRegex(ValueError, "Different 017"):
                review._rules_inverse(tables | {"baseline.json": b"{}"})
            tables = review._rules_inverse(tables)
            self.assertEqual(frozen.digest(tables.items()), review.DEVTOOL_TABLES)
            current = review.DEVTOOL
        if current == review.DEVTOOL:
            previous = review._matrix_inverse(tables, review.DEVTOOL)
            self.assertEqual(frozen.digest(previous.items()), review.MATRIX_TABLES)
            path = "features/F24.jsonl"
            latest = json.loads(tables[path].splitlines()[93])
            earlier = json.loads(previous[path].splitlines()[93])
            self.assertEqual(latest["revision"], review.DEVTOOL_PRODUCT)
            self.assertEqual(earlier["revision"], review.MATRIX_PRODUCT)
            self.assertIn("0.35.14", latest["failure"])
            self.assertNotIn("0.35.14", earlier["failure"])
            for altered in (tables | {path: previous[path]}, previous):
                with self.assertRaisesRegex(ValueError, "matrix tables"):
                    review._matrix_inverse(altered, review.DEVTOOL)
            with self.assertRaisesRegex(ValueError, "matrix tables"):
                review._matrix_inverse(tables, review.MATRIX)
            with self.assertRaisesRegex(ValueError, "Unexpected BUILD-16"):
                review.build16_definitions(tables["changes/definitions.jsonl"], review.MATRIX)
            tables = previous
        if current in (review.MATRIX, review.DEVTOOL):
            previous = review._matrix_inverse(tables)
            self.assertEqual(frozen.digest(previous.items()), review.BUILD16_TABLES)
            path = "features/F24.jsonl"
            row = json.loads(previous[path].splitlines()[93])
            self.assertEqual(row["id"], "F24-094")
            self.assertIn("tests/build/prepare_matrix.py:235", row["checks"])
            self.assertNotIn("tests/build/prepare_matrix.py:257", row["checks"])
            with self.assertRaisesRegex(ValueError, "matrix tables"):
                review._matrix_inverse(tables | {path: previous[path]})
            with self.assertRaisesRegex(ValueError, "BUILD-16 tables"):
                review._build16_inverse(previous | {path: tables[path]})
            with self.assertRaisesRegex(ValueError, "Unexpected BUILD-16"):
                review.build16_definitions(tables["changes/definitions.jsonl"], review.BUILD16)
            with self.assertRaisesRegex(ValueError, "Unexpected BUILD-16"):
                review.build16_definitions(previous["changes/definitions.jsonl"], review.MATRIX)

    def test_all_reviewed_inventory_digests_and_untracked_changes(self):
        self.assertEqual(set(review.INVENTORIES.values()), set(review.BASELINES.values()))
        for signature, commit in review.INVENTORIES.items():
            with (
                self.subTest(commit=commit),
                patch.object(frozen, "inventory_digest", return_value=signature),
            ):
                self.assertEqual(review.inventory_commit(BOOK), commit)
        original = Path.read_bytes

        def modified(path):
            return original(path) + (b" " if path == BOOK / "sources/relocations.jsonl" else b"")

        with (
            patch.object(Path, "read_bytes", modified),
            self.assertRaisesRegex(ValueError, "inventory changes"),
        ):
            review.inventory_commit(BOOK)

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
        for origin in review.BASELINES.values():
            self.projections[self.commit] = self.projections[origin].copy()
            with patch("fe13_lab.revision", return_value=self.commit):
                a = inputs(self.commit, "origin")
                b = inputs(self.commit, "rust")
            self.assertEqual((a["backend"], a["frontend"]), (origin, origin))
            self.assertEqual((b["backend"], b["frontend"]), (origin, self.commit))
            self.assertEqual(a["matrix"], "013b64c14359afa1ff67cc3f2345e66a95a7ade4")

    def test_mixed_frontend_and_inventory_or_changed_contracts_are_not_a_baseline(self):
        for origin in review.BASELINES.values():
            for path in review.MAIN_INPUTS:
                bad = self.projections[origin].copy()
                bad[path] = "changed"
                self.projections[self.commit] = bad
                with (
                    self.subTest(origin=origin, path=path),
                    self.assertRaisesRegex(ValueError, "Review main source"),
                ):
                    review.checkout_inventory(self.commit)
            other = review.ORIGIN if origin != review.ORIGIN else review.MATRIX
            self.projections[self.commit] = self.projections[origin] | {
                "frontend": self.projections[other]["frontend"]
            }
            with self.subTest(origin=origin), self.assertRaisesRegex(ValueError, "Review main source"):
                review.checkout_inventory(self.commit)
        self.projections[self.commit] = bad | {"docs/product-inventory": "unknown"}
        with self.assertRaises(ValueError):
            review.checkout_inventory(self.commit)


if __name__ == "__main__":
    unittest.main()
