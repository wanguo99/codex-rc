"""Archived inputs cannot be confused with a current driver or another batch."""

import unittest
from unittest.mock import patch
import transition_sources as old
from scripts.build.common import read, digest


class Archived(unittest.TestCase):
    def test_binding(self):
        with self.assertRaises(ValueError):
            old.original_baseline(dict(old.review.ENGINES, webkit="other"))
        with (
            patch.object(old, "git", return_value=f"ENGINES = {old.review.ENGINES!r}\n".encode()),
            self.assertRaises(ValueError),
        ):
            old.original_baseline(old.review.ENGINES)
        self.assertEqual(old.original_digest(old.TOOLS / "baseline_profiles.py"), old.BASELINE)
        path = old.TOOLS / "transition_review.py"
        self.assertEqual(old.original_digest(path), digest(path))

    def test_batch(self):
        for number, other in (("007", "010"), ("010", "007")):
            record = read(old.ROOT / "docs/acceptance" / number / "upload-transport.json")
            with self.assertRaises(ValueError):
                old.validate(other, record)
            with self.assertRaises(ValueError):
                old.validate("999", record)
            record["source"]["groups"]["D"]["web"] = "0" * 64
            with self.assertRaises(ValueError):
                old.validate(number, record)
