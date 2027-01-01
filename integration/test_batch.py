"""Regression checks for immutable batches and incremental triage."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import batch


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.pins = batch.read_pins(Path(__file__).parent / "batches/001.json")

    def test_mapping(self):
        for branch, path, expected in [
            ("main", "frontend/src/a.ts", "AC"),
            ("main", "backend/server.py", "AB"),
            ("main", "rust-frontend/src/view.ts", "ABCD"),
            ("main", "rust/src/main.rs", "ABCD"),
            (batch.INT, "rust-frontend/package-lock.json", "ABCD"),
            (batch.INT, "rust/Cargo.lock", "ABCD"),
            (batch.FE, "rust-frontend/package-lock.json", "BD"),
            (batch.BE, "rust/Cargo.toml", "CD"),
            (batch.FE, "scripts/frontend_acceptance/pair.py", "BD"),
            (batch.BE, "docs/api-v2.json", "ABCD"),
            ("main", "docs/events-v2.json", "ABCD"),
            ("main", "docs/product-inventory/features/F02.jsonl", "ABCD"),
            ("main", "configs/build/profile.toml", "ABCD"),
            (batch.INT, "integration/batches/002.json", ""),
            (batch.FE, "docs/progress/frontend.jsonl", ""),
        ]:
            with self.subTest(path=path):
                self.assertEqual(batch.groups(branch, path), expected)

    def test_pin_is_exclusive(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(batch, "validate"),
            patch.object(batch, "heads", return_value=self.pins),
        ):
            dest = Path(tmp) / "pins.json"
            batch.pin(dest, self.pins)
            with self.assertRaises(FileExistsError):
                batch.pin(dest, self.pins)
            self.assertEqual(batch.read_pins(dest), self.pins)

    def test_race_does_not_publish(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(batch, "validate"),
            patch.object(batch, "heads", return_value=self.pins | {batch.FE: "a" * 40}),
        ):
            dest = Path(tmp) / "pins.json"
            with self.assertRaisesRegex(ValueError, "changed"):
                batch.pin(dest, self.pins)
            self.assertFalse(dest.exists())

    def test_bad_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "pins.json"
            for wrong in ({}, self.pins | {"main": "HEAD"}, self.pins | {"unexpected": "d" * 40}):
                dest.write_text(json.dumps(wrong))
                with self.assertRaises(ValueError):
                    batch.read_pins(dest)
            dest.write_text('{"main": "a", "main": "b"}')
            with self.assertRaises(ValueError):
                batch.read_pins(dest)

    def test_change_scans_both_sides_of_rename_and_rejects_rewrite(self):
        after = self.pins | {"main": "b" * 40}
        with (
            patch.object(batch, "ancestor"),
            patch.object(batch, "git", return_value=b"frontend/src/a.js\0backend/b.py\0") as git,
        ):
            self.assertEqual(batch.changes(self.pins, after)["main"]["review"], list("ABC"))
            self.assertIn("--no-renames", git.call_args.args)
        with patch.object(batch, "git", side_effect=batch.subprocess.CalledProcessError(1, "git")):
            with self.assertRaisesRegex(ValueError, "fast-forward"):
                batch.changes(self.pins, after)

    def test_wrong_source_layout(self):
        response = [b"", b"rust-frontend\n", b"tree\n", b"rust\nrust-backend\n"]
        with (
            patch.object(batch, "ancestor"),
            patch.object(batch, "oid", side_effect=lambda root, sha: sha[:40]),
            patch.object(batch, "git", side_effect=response),
        ):
            with self.assertRaisesRegex(ValueError, "layout"):
                batch.validate(self.pins)

    def test_unrelated_worktree_rejected(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            batch.replay("prepare", self.pins, batch.ROOT / "unexpected")


if __name__ == "__main__":
    unittest.main()
