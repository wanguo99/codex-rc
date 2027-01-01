"""Do not turn duplicate references, old evidence or a targeted run into acceptance."""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

import coverage_review as review


class Review(unittest.TestCase):
    def test_reader_tables_keep_missing_groups_and_indirect_features_separate(self):
        batches = json.loads(review.ARCHIVE.read_text())["batches"]
        summary = review.ARCHIVE.with_suffix(".md").read_text()
        for kind, fields in (("W", ("partial", "absent")), ("F", ("partial", "indirect", "noReference"))):
            for number, batch in batches.items():
                lines = [
                    line
                    for line in summary.splitlines()
                    if line.startswith(f"|[{number}]")
                    and ("/features.tsv" if kind == "F" else "/interactions.tsv") in line
                ]
                self.assertEqual(len(lines), 1)
                expected = []
                for group in "ABCD":
                    if group not in batch["groups"]:
                        expected.append("未装配")
                        continue
                    counts = batch["groups"][group][kind]
                    expected.append(" / ".join(f"{counts[field]:,}" for field in fields))
                if kind == "W":
                    expected.extend(f"{batch[k]:,}" for k in ("allIndexedGroups", "noIndexedGroup"))
                self.assertEqual(lines[0].split("|")[2:-1], expected)

    def test_reference_counts_are_not_credits(self):
        features = {"F01-001", "F01-002", "F01-003"}
        owners = {"W01-001": ["F01-001", "F01-002"], "W01-002": ["F01-003"]}
        refs = {"W01-001": ["first#2", "retry#1", "other#3"], "F01-001": ["case#1"]}
        result = review.group_summary(features, owners, refs, {"W01-001", "W01-002"})
        self.assertEqual(
            result["W"],
            dict(partial=1, absent=1, references=3, repeatedIDs=1, excessReferences=2, stopped=2, mixed=1),
        )
        f = result["F"]
        self.assertEqual((f["partial"], f["indirect"], f["noReference"], f["absent"]), (1, 1, 1, 2))

    def test_inactive_unknown_or_duplicate(self):
        for refs, stops in [
            ({"W01-002": ["case#1"]}, set()),
            ({}, {"W01-002"}),
            ({"W01-001": ["a", "a"]}, set()),
            ({"W01-001": []}, set()),
        ]:
            with self.subTest(refs=refs, stops=stops), self.assertRaises(ValueError):
                review.group_summary({"F01-001"}, {"W01-001": ["F01-001"]}, refs, stops)
        with (
            patch.object(review, "read_rows", return_value=[{"F": "F01-001"}] * 2),
            self.assertRaises(ValueError),
        ):
            review.table(Path("features.tsv"), "F", {"F01-001"})

    def test_conditional_and_stop_use_separate_sources(self):
        key = "W01-001"
        row = [key, "—", "部分验证", ["2"], ["14"], ["2"], ["3"], ["4"], ["5"], ["6"]]
        refs, stops = review.attributes({key: {}}, "B", {"B": {key: row}})
        self.assertEqual(refs, {key: ["scenarios#2", "archive#2", "archive#3"]})
        self.assertEqual(stops, {key: ["scenarios#14"]})

    def test_duplicate_logs_cannot_supply_tagged_observations(self):
        first = ("h", ("018", "D", "one", "chromium", "touch"), "a#1", False, True)
        second = (first[0], first[1], "b#1", False, True)
        self.assertEqual(review.repeat_traces([first, second]), [["a#1", "b#1"]])
        for key, value in [
            (1, ("019", *first[1][1:])),
            (1, ("018", "B", *first[1][2:])),
            (3, True),
            (4, False),
        ]:
            changed = list(second)
            changed[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                review.repeat_traces([first, changed])

    def test_pinned_indexes(self):
        rebuilt = review.build()
        self.assertEqual(
            json.dumps(rebuilt, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            review.ARCHIVE.read_text(),
        )
        groups = rebuilt["batches"]
        self.assertEqual(groups["017"]["groups"]["D"]["W"]["partial"], 1739)
        self.assertEqual(groups["019"]["groups"]["C"]["W"]["mixed"], 3)
        self.assertEqual(groups["021"]["groups"]["B"]["pairedStates"]["no-report"], 8)
        self.assertEqual(set(groups["023"]["groups"]), {"B", "D"})
        self.assertEqual(groups["023"]["groups"]["D"]["F"]["partial"], 0)
        self.assertEqual(groups["023"]["groups"]["D"]["W"]["partial"], 19)
