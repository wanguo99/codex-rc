"""Prevent cross-batch or repeated H091 and H101 receipts from passing the 022 recheck."""

from copy import deepcopy
import unittest

from decision_022 import ordered


class Comparison(unittest.TestCase):
    def setUp(self):
        self.examples = [
            dict(
                batch="same",
                pins={"main": "same"},
                driver="same",
                attempt=str(i),
                rows=[dict(group=g, case=c) for c in ("H091", "H101")],
            )
            for i, g in enumerate("ABCD")
        ]

    def test_each_slot_is_independent(self):
        rows = ordered(self.examples)["rows"]
        self.assertEqual("".join(r["group"] for r in rows), "AABBCCDD")
        self.assertEqual([r["case"] for r in rows], ["H091", "H101"] * 4)
        self.assertEqual(len(self.examples[0]["rows"]), 2)

    def test_wrong_inputs_are_not_reusable(self):
        for change in (
            dict(batch="other"),
            dict(pins={}),
            dict(driver="other"),
            dict(attempt="0"),
            dict(rows=[]),
            dict(extra=True),
            dict(rows=self.examples[0]["rows"]),
        ):
            broken = deepcopy(self.examples)
            broken[3].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                ordered(broken)
        with self.assertRaises(ValueError):
            ordered(self.examples[:3])
