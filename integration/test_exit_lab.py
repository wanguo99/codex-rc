"""Offline source and shutdown observations for INT-013. No service is started."""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

import exit_lab as lab


class ExitSources(unittest.TestCase):
    def test_only_reviewed_combinations(self):
        self.assertEqual(set(lab.INPUTS), {"001", "007", "017"})
        for number in lab.INPUTS:
            pins = lab.read_pins(lab.ROOT / f"integration/batches/{number}.json")
            versions = json.loads((lab.ROOT / f"docs/acceptance/{number}/versions.json").read_bytes())
            self.assertEqual(pins, {k: v["commit"] for k, v in versions["branches"].items()})
            lab.review(pins)
            for branch in pins:
                with self.subTest(number=number, branch=branch), self.assertRaises(ValueError):
                    lab.review(pins | {branch: "0" * 40})
        first, latest = (lab.read_pins(lab.ROOT / f"integration/batches/{n}.json") for n in ("001", "007"))
        for wrong in (
            first | {lab.BE: latest[lab.BE]},
            lab.read_pins(lab.ROOT / "integration/batches/006.json"),
        ):
            with self.assertRaises(ValueError):
                lab.review(wrong)

    def test_changed_fixture_or_helpers_stop_before_instrumentation(self):
        pins = lab.read_pins(lab.ROOT / "integration/batches/007.json")
        with patch.object(lab, "extract"), patch.object(Path, "write_text") as write:
            for value, label in (("changed", "shutdown script"), (lab.FIXTURE, "shutdown helpers")):
                with (
                    patch.object(lab, "digest", return_value=value),
                    self.assertRaisesRegex(ValueError, label),
                ):
                    lab.setup(Path("unused"), pins)
            write.assert_not_called()


class ExitRecords(unittest.TestCase):
    def test_keep_failure_and_omit_unreached_restart(self):
        self.assertEqual(
            lab.parse(1, b"exit 2 -2\n"),
            dict(firstSigint=-2, restartedSigterm=None, passed=False),
        )
        self.assertEqual(
            lab.parse(1, b"exit 2 0\nexit 15 -15\n"),
            dict(firstSigint=0, restartedSigterm=-15, passed=False),
        )

    def test_missing_duplicate_reversed_or_conflicting_exits(self):
        for code, output in (
            (1, b""),
            (0, b"exit 2 0\n"),
            (0, b"exit 2 0\nexit 2 0\nexit 15 0\n"),
            (0, b"exit 15 0\nexit 2 0\n"),
            (0, b"exit 2 0\nexit 9 0\n"),
            (1, b"exit 2 -2\nexit 15 0\n"),
            (1, b"exit 2 0\nexit 15 0\n"),
            (0, b"exit 2 -2\n"),
        ):
            with self.subTest(code=code, output=output), self.assertRaises(ValueError):
                lab.parse(code, output)

    def test_first_batch_ledger_matches_the_original_builds_and_schema(self):
        evidence = lab.ROOT / "docs/acceptance/001"
        matrix = json.loads((evidence / "matrix.json").read_bytes())
        rows = [json.loads(line) for line in (evidence / "exit-samples.jsonl").read_bytes().splitlines()]
        success = lab.parse(0, b"exit 2 0\nexit 15 0\nother output stays private\n")
        self.assertEqual(success, dict(firstSigint=0, restartedSigterm=0, passed=True))
        self.assertEqual(
            rows,
            [
                dict(
                    **success,
                    batch=matrix["batch"],
                    group=group,
                    run=matrix["groups"][group]["run"],
                    ordinal=number,
                    fixture=lab.FIXTURE,
                )
                for number in range(1, 21)
                for group in "CD"
            ],
        )


if __name__ == "__main__":
    unittest.main()
