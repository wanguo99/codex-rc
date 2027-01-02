"""Exercises only source pinning and published sanitized receipts. Never starts a product."""

from pathlib import Path
import unittest
from unittest.mock import patch

import candidate_methods as launcher
import candidate_method_receipts as checks
import catalog_version
import local_helpers
import models_lab
from scripts.build.common import digest


class Methods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = checks.Public()
        cls.matrix = cls.inputs.matrix

    def test_reject_changed_pins_or_matrix(self):
        for key in launcher.PINS:
            with patch.object(launcher, "read_pins", return_value=launcher.PINS | {key: "0" * 40}):
                with self.assertRaises(ValueError):
                    launcher.reviewed()
        with patch.object(launcher, "MATRIX", "0" * 64), self.assertRaises(ValueError):
            launcher.reviewed()

    def test_original_selectors_not_modified(self):
        models = launcher.harness("models")
        local = launcher.harness("local-helpers")
        catalog = launcher.harness("catalog-version")
        self.assertEqual(catalog.MATRICES, {launcher.NUMBER: (launcher.BATCH, launcher.MATRIX)})
        self.assertNotIn(launcher.NUMBER, catalog_version.MATRICES)
        self.assertNotEqual(local.MATRICES, local_helpers.MATRICES)
        self.assertNotEqual(models.MODEL_WEB, models_lab.MODEL_WEB)
        with self.assertRaises(ValueError):
            models_lab.reviewed_sources(launcher.PINS)
        with self.assertRaises(ValueError):
            launcher.harness("unknown")

    def test_denominators_and_all_probes(self):
        checks.verify(self.inputs)
        self.assertEqual(len(checks.reference_y(self.inputs.read("reference-Y"), self.matrix)), 19)
        self.assertEqual(checks.catalog(self.inputs.read("catalog-version"), self.matrix), set("AB"))
        models = checks.model(self.inputs.read("models"), self.matrix)
        self.assertEqual(len(models), 12)
        self.assertEqual([(g, k) for g, k, ok, _ in models if not ok], [(g, "empty") for g in "ABCD"])

    def test_attempt_identity_time_and_order(self):
        data = self.inputs.read("models")
        sha = digest(launcher.BOOK / "models.json")
        for change in ("same", "reordered", "swapped", "receipt", "extra"):
            summary = self.inputs.read("model-attempts")
            first, second = summary["attempts"]
            if change == "same":
                second["records"] = first["records"]
            elif change == "reordered":
                second["records"].reverse()
            elif change == "swapped":
                second["records"][0][1] = "cycle"
            elif change == "receipt":
                second["receipt"] = "f" * 64
            else:
                second["records"].append(second["records"][-1])
            with self.assertRaises(ValueError):
                checks.verify_attempts(summary, data, sha, self.matrix)

    def test_case_cannot_be_upgraded_to_pass(self):
        models = self.inputs.read("models")
        models["groups"]["B"]["cases"][1]["passed"] = True
        with self.assertRaises(ValueError):
            checks.model(models, self.matrix)
        record = self.inputs.read("direct")
        record["cases"]["DirectReads.test_F19_007_empty_name"]["status"] = "ok"
        with self.assertRaises(ValueError):
            checks.direct(record)

    def test_wrong_web_group_and_missing_stage(self):
        reference = self.inputs.read("reference-Y")
        reference["groups"]["B"]["web"] = reference["groups"]["A"]["web"]
        with self.assertRaises(ValueError):
            checks.reference_y(reference, self.matrix)
        web = self.inputs.read("catalog-version")
        del web["groups"]["A"]["cases"][1]["stages"]["change"]
        with self.assertRaises(ValueError):
            checks.catalog(web, self.matrix)
        with self.assertRaises(ValueError):
            self.inputs.bind(Path("relative"))


if __name__ == "__main__":
    unittest.main()
