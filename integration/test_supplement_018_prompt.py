"""INT-006: keep the original TAP references, each mode and revision evidence distinct."""

from copy import deepcopy
import json
import unittest

import supplement_018_prompt as probe
import supplement_018_prompt_results as audit


class PromptSupplement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix = json.loads((probe.BASE / "matrix.json").read_bytes())
        cls.rows = [json.loads(line) for line in (probe.BASE / "prompt.jsonl").read_bytes().splitlines()]

    def test_prior_ui_indexes_and_independent_runs(self):
        for group, row in zip("AB", self.rows[:2], strict=True):
            audit.exact(audit.prior(group, self.matrix["groups"][group]), row)
        self.assertEqual(len({row["attempt"] for row in self.rows}), 3)
        audit.verify(self.rows[2:], self.matrix)
        self.assertEqual(sum(row["tap"]["pass"] for row in self.rows[2:]), 24)

    def test_reject_missing_duplicate_or_mixed_inputs(self):
        rows = self.rows[2:]
        for wrong in (rows[:-1], rows[:1] * 2 + rows[2:], [dict(rows[0], run=rows[-1]["run"])] + rows[1:]):
            with self.assertRaises(ValueError):
                audit.verify(wrong, self.matrix)
        with self.assertRaises(ValueError):
            probe.instrument(b"changed fixture")

    def test_unchanged_tap_cannot_hide_extra_writes(self):
        rows = deepcopy(self.rows[2:])
        rows[1]["tap"]["verified"][2][1].append(1)
        with self.assertRaises(ValueError):
            audit.verify(rows, self.matrix)
        rows = deepcopy(self.rows[2:])
        rows[1]["tap"]["verified"][0][2] = 1
        with self.assertRaises(ValueError):
            audit.verify(rows, self.matrix)

    def test_tap_needs_each_action_in_order(self):
        lines = []
        for index, measurement in enumerate(self.rows[2]["tap"]["verified"], 1):
            lines += [
                "# MANAGEMENT " + json.dumps(measurement),
                f"ok {index} - {probe.PREFIX}{measurement[0]}",
            ]
        log = "\n".join(
            lines + ["# tests 4", "# pass 4", "# fail 0", "# cancelled 0", "# skipped 0", "# todo 0"]
        )
        self.assertEqual(probe.summary(log, 0), self.rows[2]["tap"])
        for bad in (
            log.replace(lines[0], lines[2]),
            log.replace(lines[3], lines[5]),
            log.replace(lines[-2], ""),
            log.replace("# skipped 0", "# skipped 1"),
        ):
            with self.assertRaises(ValueError):
                probe.summary(bad, 0)
