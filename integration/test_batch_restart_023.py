"""Recovery must not rewrite an invalid receipt or accept an incomplete observation."""

import json
import unittest

import batch_restart_023 as probe


def parse(rows):
    lines = ["RC023 " + json.dumps(row) for row in rows]
    lines.append("PASS: 1 v2 HTTP operations validated against the reference route models")
    return probe.observe("\n".join(lines).encode("ascii"), "D", probe.CASE)


class RestartEvidence(unittest.TestCase):
    def setUp(self):
        self.rows = [
            ["confirmed", "confirmed", "confirmed", True, 200, True, "confirmed", 1, 2, 1, 0, 0],
            ["awaiting_confirmation"] * 3 + [True, 404, False, None, 1, 2, 1, 0, 0],
            ["unknown", "unknown", "unknown", True, 200, True, "unknown", 1, 2, 1, 0, 0],
        ]

    def test_recovery_cannot_hide_a_write_or_replay(self):
        self.assertTrue(probe.conforms(probe.CASE, "D", parse(self.rows)))
        for column, value in enumerate(
            ["awaiting_confirmation", "unknown", "unknown", False, 200, True, "unknown", 2, 3, 2, 1, 1]
        ):
            if column:
                rows = [r.copy() for r in self.rows]
                rows[1][column] = value
                with self.subTest(column=column):
                    self.assertFalse(probe.conforms(probe.CASE, "D", parse(rows)))

    def test_all_controls_required_in_order(self):
        for subset in (self.rows[:-1], self.rows[::-1], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                parse(subset)
        self.rows[1][7] = True
        with self.assertRaises(ValueError):
            parse(self.rows)

    def test_real_program_verdicts_from_separate_backups(self):
        for batch, passed in (("022", False), ("023", True)):
            record = probe.reader.load(probe.current.DOC / f"restart-{batch}.json")
            (row,) = record["rows"]
            self.assertEqual(record["pins"], probe.pins_for(batch))
            self.assertEqual(record["driver"], probe.digest(probe.Path(probe.__file__)))
            self.assertEqual(probe.conforms(row["case"], row["group"], parse(row["observed"])), passed)
            self.assertEqual(row["state"], "passed" if passed else "difference")
