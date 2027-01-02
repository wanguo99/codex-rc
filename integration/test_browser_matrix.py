"""Checks for paired-input reporting, including unresolved and repeated failures."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from browser_matrix import compare, read, verdict


def metadata(groups="ABCD"):
    return {"batch": "batch", "groups": {k: dict(run=k) for k in groups}}


def example(group, **extra):
    data = dict(
        batch="batch",
        group=group,
        run=group,
        engine="chromium",
        view="desktop",
        case="history",
        checks=["W08-119"],
        exit=0,
        passed=True,
        assets=True,
        browser="158",
    )
    return data | extra


class Comparison(unittest.TestCase):
    def test_same_keys_only(self):
        rows, totals, profiles = compare(
            [
                (
                    "sample",
                    [
                        example("A"),
                        example("B", view="touch"),
                        example("C", case="clients"),
                        example("D", engine="webkit"),
                    ],
                )
            ],
            metadata(),
        )
        self.assertEqual(len(rows), 4)
        self.assertEqual(profiles["场景"], {"缺组": 3})
        self.assertEqual(profiles["先导"], {"缺组": 1})
        self.assertEqual(totals["D"]["场景"], {"通过": 1})

    def test_retry_cannot_mask_failure(self):
        failed = example("D", passed=False, exit=1, reason="timeout", failure="W08-120")
        rows, totals, profiles = compare(
            [("first", [example("C"), failed]), ("second", [example("C"), example("D")])], metadata("CD")
        )
        self.assertEqual(profiles["场景"], {"D": 1, "全过": 1})
        self.assertEqual(totals["D"]["场景"], {"超时": 1, "通过": 1})
        self.assertEqual(rows[0][-3:], ["2", "超时", "W08-120"])
        self.assertEqual(rows[0][4:6], ["CD", "D"])
        self.assertEqual(rows[1][4:6], ["CD", ""])

    def test_gap_is_a_failure_even_with_exit_zero(self):
        r = example("C", passed=False, reason="gap-reproduced", failure="W08-120.gap")
        self.assertEqual(verdict(r, metadata()), "已复现差距")
        for changes in (dict(passed=True), dict(exit=1), dict(assets=False), dict(failure="W08-120")):
            with self.assertRaises(ValueError):
                verdict(r | changes, metadata())

    def test_reject_mixed_or_ambiguous_reports(self):
        for row in [
            example("C", batch="other"),
            example("C", run="D"),
            example("C", assets=False),
            example("C", passed=1),
            example("C", browser="139"),
            example("A"),
            example("C", checks=[]),
            example("D", passed=False, exit=1, reason="assertion", failure="raw output"),
        ]:
            with self.assertRaises(ValueError):
                compare([("mix", [example("D"), row])], metadata("CD"))
        with self.assertRaises(ValueError):
            compare([("dup", [example("C"), example("C")])], metadata())

    def test_truncated_partial_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "exit-samples.jsonl").write_text("non-browser")
            self.assertFalse(list(read(path, {})))
            (path / "unknown.jsonl").write_text("{}")
            with self.assertRaises(ValueError):
                list(read(path, {}))
