"""Do not count the follow-up inputs twice or substitute the diagnostic attempts."""

from copy import deepcopy
import unittest

import import_023_other as suite


class RemainingInputs(unittest.TestCase):
    def setUp(self):
        self.data = suite.load(suite.PUBLIC)

    def test_complete_and_disjoint(self):
        self.assertEqual(suite.check(self.data), 0)
        self.assertEqual(len(set(suite.OTHER) | set(suite.base.CASES)), 21)
        for other in (self.data["rows"][1:], self.data["rows"][::-1]):
            with self.assertRaises(ValueError):
                suite.check(self.data | {"rows": other})

    def test_cannot_relabel_diagnostics_or_merge_versions(self):
        first = suite.load(suite.FIRST)
        for field, value in (
            ("diagnostic", True),
            ("attempt", first["rows"][-1]["attempt"]),
            ("group", "B"),
            ("batch", "0" * 32),
            ("selector", "f" * 64),
            ("fixture", "0" * 64),
        ):
            data = deepcopy(self.data)
            data["rows"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                suite.check(data)

    def test_missing_actual_reconnect_is_not_valid(self):
        service = self.data["rows"][0]["service"]
        service["statuses"] = [row for row in service["statuses"] if row[0] != "H075"]
        service["samples"] = len(service["statuses"])
        with self.assertRaises(ValueError):
            suite.check(self.data)
