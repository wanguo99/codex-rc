"""Reject substituted historical rows, candidate attribution and unsupported closure."""

import unittest
import recheck_ledger as ledger


class LedgerTests(unittest.TestCase):
    def test_each_original_input(self):
        ledger.run()

    def test_substitutions(self):
        base = ledger.table(ledger.ISSUES / "review.tsv")
        current = ledger.table(ledger.ISSUES / "recheck.tsv")
        for i, field, value in (
            (6, 15, current[12][15]),
            (1, 14, "已复验关闭（017）"),
            (1, 15, "通过"),
            (18, 3, "initial.tsv#3"),
            (33, 4, "专项通过"),
            (44, 11, "../secrets"),
            (51, 11, ""),
        ):
            changed = current[i - 1].copy()
            changed[field] = value
            with self.subTest(i=i, field=field), self.assertRaises(ValueError):
                ledger.compare(changed, base[i - 1], i)
