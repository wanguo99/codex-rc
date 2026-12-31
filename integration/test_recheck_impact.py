import unittest
from unittest.mock import patch

import recheck_impact as delta


class ImpactTests(unittest.TestCase):
    def test_do_not_skip_test_inputs(self):
        for name in (
            "docs/issues/review.tsv",
            "docs/product-inventory/README.md",
            "integration/batches/017.json",
            "rust-frontend/package-lock.json",
            "other.file",
        ):
            self.assertEqual(delta.classify(delta.FE, name)[1], "ABCD")
        self.assertEqual(delta.classify("main", "docs/progress/frontend.md"), ("review-doc", ""))

    def test_core_expands_and_sides_are_separate(self):
        self.assertEqual(delta.classify(delta.BE, "rust/src/identity.rs")[1], "ABCD")
        self.assertEqual(delta.classify("main", "frontend/src/widget.vue")[1], "AC")
        self.assertEqual(delta.classify(delta.FE, "rust-frontend/src/a.vue")[1], "BD")
        self.assertEqual(delta.classify(delta.BE, "rust/src/pty.rs")[1], "CD")
        self.assertEqual(delta.classify(delta.batch.INT, "rust/src/pty.rs")[1], "ABCD")

    def test_no_credit_or_silent_skips(self):
        data = delta.report({}, {}, ["W18-512", "F99-999", "INT-059"])
        self.assertIn("INT-009", data["issues"])
        self.assertIn("delivery", data["paired"])
        self.assertIn("F99-999", data["unmapped"])
        self.assertIn("INT-059", data["noPaired"])
        self.assertFalse(data["credit"])

    def test_fast_forward_required(self):
        with patch.object(delta.batch, "ancestor", side_effect=ValueError):
            with self.assertRaises(ValueError):
                delta.impact("main", "a", "b", {}, {})
