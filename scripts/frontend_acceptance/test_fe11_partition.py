"""Original runs must cover exactly the enrolled tests once, even when partitioned."""

import unittest
from pathlib import Path

from fe11_partition import inspect, ordered, validate_modules, verify_titles, ADDED


class PartitionTests(unittest.TestCase):
    def test_no_omissions_replacements_or_replays(self):
        validate_modules([["b"], ["a", "c"]], list("abc"))
        for parts in [[["a"], ["c"]], [["a", "d"], ["c"]], [["a", "b"], ["b", "c"]]]:
            with self.assertRaises(ValueError):
                validate_modules(parts, list("abc"))

    def test_no_changes_to_old_tests(self):
        baseline = ordered(["first", "last"])
        verify_titles(["first", *ADDED, "last"], baseline, ADDED)
        for titles in [["last", *ADDED, "first"], ["first", "last"], ["first", *ADDED, "changed"]]:
            with self.assertRaises(ValueError):
                verify_titles(titles, baseline, ADDED)

    def test_reject_filter_or_different_snapshot(self):
        for meta in [dict(owner="stage"), dict(engineOverride=True), dict(snapshot="other")]:
            with self.assertRaises(ValueError):
                inspect(Path(__file__).parent, dict(seconds=4, jobs=2, **meta), {"snapshot": "original"})
