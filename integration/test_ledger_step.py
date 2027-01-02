"""Ledger comparison rejects scope changes and preserves quiet evidence updates."""

from copy import deepcopy
import unittest

from ledger_step import diff


class Updates(unittest.TestCase):
    def test_revisions(self):
        old = {name: [] for name in ("features.tsv", "operations.tsv", "websocket.tsv")}
        rows = [["W", "名称", "状态", "来源提交", "证据"], ["W", "title", "partial", "first", "file"]]
        old["interactions.tsv"] = rows
        new = deepcopy(old)
        new["interactions.tsv"][1][-2] = "next"
        self.assertEqual(diff(old, new), [rows[1] + ["partial", "next", "file"]])
        for name in old:
            with self.subTest(table=name):
                changed = deepcopy(new)
                changed[name].append(["different"])
                with self.assertRaises(ValueError):
                    diff(old, changed)
        new["interactions.tsv"][1][1] = "other"
        with self.assertRaises(ValueError):
            diff(old, new)
