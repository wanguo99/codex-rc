"""Offline checks for the 010 W16-214 review."""

from copy import deepcopy
import json
import unittest

import expired_upload as review


class ExpiryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(review.checked(review.REPORT, review.REVIEWED))

    def test_preserve_all_earlier_attempts_and_adjacent_tasks(self):
        archives = review.history()
        self.assertEqual(archives, self.data["archives"])
        totals = {}
        for scope, group in archives.items():
            cases = group["cases"]
            hits = [v for k, v in cases.items() if "-expired-" in k]
            self.assertEqual(len(hits), 6)
            totals[scope] = [sum(v[i][3] == "observed" for v in hits) for i in (0, -1)]
            if scope.startswith("010"):
                self.assertEqual(len(cases), 30)
                self.assertEqual(sum(len(rows) for rows in cases.values()), 48 if scope == "010C" else 54)
        self.assertEqual(
            totals,
            {"001C": [5, 6], "001D": [3, 5], "007C": [3, 4], "007D": [5, 6], "010C": [6, 6], "010D": [0, 0]},
        )

    def test_preserve_synchronous_misses_and_async_observations(self):
        self.assertIsNone(self.data["nativeCounts"])
        for more, name in ((False, "first"), (True, "asyncCallers")):
            evidence = self.data[name]
            self.assertEqual(review.mock(more, public=evidence), evidence)
            for row in evidence["observations"]["chromium"]:
                self.assertIs(row["matched"], more)
                self.assertEqual(row["readSites"], [[33856]] if more else [[]])

    def test_anonymous_recheck_cannot_replace_an_upload_outcome(self):
        source = self.data["first"]["observations"]["firefox"]
        for idx, key, value in (
            (0, "files", ["first"]),
            (1, "requests", ["H086", "H027"]),
            (1, "replies", [["H086", 401], ["H027", 200]]),
            (1, "files", ["first", "second"]),
            (1, "writes", [1, 0, 0]),
            (1, "events", 2),
            (0, "anonymous", False),
            (0, "anonymous", 1),
            (0, "workspaces", 1),
            (0, "unexpected", "extra"),
        ):
            row = deepcopy(source[idx])
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.check_row(row, "firefox", "desktop", row["deny"], False)

    def test_mock_sources_cannot_be_interchanged(self):
        later = self.data["asyncCallers"]
        for key, value in (
            ("group", "B"),
            ("job", self.data["first"]["source"]["job"]),
            ("exit", {"chromium": 1}),
        ):
            item = deepcopy(later)
            item["source"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.mock(True, public=item)


if __name__ == "__main__":
    unittest.main()
