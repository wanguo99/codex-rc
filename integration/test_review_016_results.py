"""Never replace a missing raw check with a diagnostic or another group's result."""

from copy import deepcopy
import json
import unittest

import review_016_results as audit


class Comparison(unittest.TestCase):
    def test_bound(self):
        data = list(audit.inputs())
        self.assertEqual(len({item[-1] for item in data}), 4)

    def test_mismatch(self):
        number = "016"
        _, book = audit.reviewed(number)
        rows = list(
            map(
                json.loads,
                (audit.ROOT / "docs/acceptance/016/reconcile-detail.jsonl").read_text().splitlines(),
            )
        )
        for change in [
            dict(passed=1),
            dict(browser="other"),
            dict(checks=audit.CHECKS),
            dict(batch=book["groups"]["B"]["run"]),
            dict(exit=False),
        ]:
            other = deepcopy(rows)
            next(row for row in other if row["case"] == "reconcile").update(change)
            with self.assertRaises(ValueError):
                audit.check(number, True, other, book)
        for invalid in [rows[:-1], rows + [rows[0]], rows[:-1] + [rows[0]]]:
            with self.assertRaises(ValueError):
                audit.check(number, True, invalid, book)
