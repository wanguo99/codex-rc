"""Do not promote a subset, a synthetic release or a wrong W mapping."""

from copy import deepcopy
import json
import unittest

from review_boundaries import BOUNDARIES, boundary_index


class BoundaryEvidence(unittest.TestCase):
    def setUp(self):
        self.records = [json.loads(line) for line in BOUNDARIES.read_text().splitlines()]

    def test_shared_and_noncontiguous_refs(self):
        refs = boundary_index(self.records)
        self.assertEqual(len(refs), 12)
        for key, lines in {
            "W24-015": [9, 11],
            "W24-191": [12, 13, 14, 15, 16],
            "W24-192": [10, 17, 18, 19, 20, 21],
            "W07-045": [24, 25, 26, 31, 32, 33],
            "W07-091": [27, 28],
        }.items():
            self.assertEqual(refs[key], [f"{BOUNDARIES.name}:{line}" for line in lines])

    def test_incomplete_or_duplicate_branch(self):
        with self.assertRaises(ValueError):
            boundary_index(self.records[:-1])
        self.records[17] = self.records[16]
        with self.assertRaises(ValueError):
            boundary_index(self.records)

    def test_wrong_snapshot_or_input(self):
        for field, value in (
            ("touch", "dom"),
            ("panel", 17),
            ("planDetails", 0),
            ("swipeNonAuthWrites", 1),
            ("exit", 1),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                records = deepcopy(self.records)
                records[0]["engines"]["chromium"][field] = value
                boundary_index(records)

    def test_wrong_branch_or_missing_engine(self):
        for key, field, value in (
            ("W24-191.negative", "ids", ["W24-192"]),
            ("W24-191.negative", "before", {"chromium": False, "webkit": False, "firefox": True}),
            ("W24-191.available", "before", {"chromium": False}),
            ("W24-192.negative.moved", "id", "W24-192.negative"),
            ("W24-192.disabled-cycle", "input", "desktop"),
            ("W04-006.revoked", "test", self.records[1]["test"]),
            ("W06-006.nested", "passed", {"chromium": True}),
            ("menu.commit-header", "ids", ["W07-039", "W07-091"]),
            ("plan.account-replaced", "forcedEnd", False),
            ("menu.epoch-replaced", "browserEnd", {"chromium": True, "webkit": True, "firefox": False}),
            ("menu.account-replaced", "browserEnd", {"chromium": True, "webkit": False, "firefox": False}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                records = deepcopy(self.records)
                next(r for r in records[1:] if r["id"] == key)[field] = value
                boundary_index(records)


if __name__ == "__main__":
    unittest.main()
