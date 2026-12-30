"""Never infer a four-group regression from matching product commits in other batches."""

import unittest
from unittest.mock import patch
from pathlib import Path

from batch import ROOT, INT, read_pins
import candidate_series as series
import observations as obs
import evidence
import archive_triage


class CandidateSeries(unittest.TestCase):
    def test_unique_full_receipts(self):
        self.assertEqual(len(obs.NUMBERS), len(obs.MATRICES))
        self.assertEqual(set(obs.NUMBERS.values()), set(obs.MATRICES))
        for n, b in obs.NUMBERS.items():
            pins = read_pins(ROOT / f"integration/batches/{n}.json")
            report, reference = obs.inputs_for(ROOT / "docs/acceptance" / n, pins)
            self.assertEqual(report["batch"], b)
            self.assertEqual(set(report["groups"]), set("ABCD"))
            self.assertEqual(reference is None, n == "001")
            self.assertEqual(archive_triage.reviewed(pins)[0], n)
            with self.assertRaises(ValueError):
                archive_triage.reviewed(dict(pins, **{INT: "0" * 40}))

    def test_increment_never_allowed(self):
        pins = read_pins(ROOT / "integration/batches/009.json")
        with self.assertRaises(ValueError):
            series.candidate_number(pins)
        with self.assertRaises(ValueError):
            series.joint_sources("009", Path("."))
        with self.assertRaises(ValueError):
            archive_triage.reviewed(pins)

    def test_private_mismatch(self):
        n = "007"
        source = ROOT / "docs/acceptance" / n
        pins = read_pins(ROOT / "integration/batches/007.json")
        report, _ = obs.inputs_for(source, pins)
        version = {k: report[k] for k in ("branches", "batch")}
        seal = {k: report[k] for k in ("batch", "snapshot", "versions")}
        private = version, report["sources"], seal
        with (
            patch.dict(series.CANDIDATES, {n: (report["batch"], obs.MATRICES[report["batch"]])}),
            patch.object(evidence, "context", return_value=private),
            patch.object(
                evidence, "checked_group", side_effect=lambda root, selected, g: (None, report["groups"][g])
            ) as groups,
        ):
            self.assertEqual(series.candidate_number(pins), n)
            self.assertEqual(series.joint_sources(n, source)[2], private)
            self.assertEqual(groups.call_count, 4)
            with (
                patch.object(evidence, "checked_group", return_value=(None, {})),
                self.assertRaises(ValueError),
            ):
                series.joint_sources(n, source)
            for name in seal:
                with patch.dict(seal, {name: "0" * 32}), self.assertRaises(ValueError):
                    series.joint_sources(n, source)

    def test_unapproved_matrix(self):
        with (
            patch.dict(series.CANDIDATES, {"007": ("0" * 32, "0" * 64)}),
            self.assertRaises(ValueError),
            patch.object(evidence, "context", return_value=({"batch": obs.JOINT}, None, None)),
        ):
            series.joint_sources("007", ROOT)
