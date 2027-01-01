"""Reject substituted historical rows, candidate attribution and unsupported closure."""

import unittest
import recheck_ledger as ledger


class LedgerTests(unittest.TestCase):
    def test_each_original_input(self):
        ledger.run()

    def test_tasks_remain_distinct_from_investigation_pairs(self):
        root = ledger.DOCS / "progress"
        tasks = ledger.table(root / "integration-tasks.tsv")
        follow = ledger.table(root / "integration-018-followup.tsv")
        check = ledger.validate_progress
        for broken in (tasks[:-1], [tasks[0], *tasks[:-1]]):
            self.assertRaises(ValueError, check, broken, follow)
        for broken in (follow[:-1], follow + follow[:2], follow[::-1]):
            self.assertRaises(ValueError, check, tasks, broken)
        for field, value in (
            (0, "IT999.02.L"),
            (2, "001"),
            (3, "passed"),
            (4, ""),
            (5, "../../AGENTS.md"),
            (5, "../issues/unknown.md"),
        ):
            changed = [row.copy() for row in follow]
            changed[0][field] = value
            with self.subTest(field=field, value=value):
                self.assertRaises(ValueError, check, tasks, changed)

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

    def test_separate_finding_range(self):
        data = ledger.table(ledger.ISSUES / "018-new.tsv")
        for i, field, value in [
            (0, 0, "INT-067"),
            (0, 1, "020"),
            (1, 2, "ABCA"),
            (2, 8, "019/../017/README.md"),
            (3, 9, "关闭"),
            (3, 9, "已通过"),
            (4, 3, "main|main"),
            (4, 8, "018/upload.md|018/upload.md"),
            (7, 3, "unknown"),
            (96 - 68, 2, "AB"),
            (97 - 68, 8, "022/README.md"),
            (98 - 68, 8, "023/../022/README.md"),
            (99 - 68, 2, "CD"),
            (100 - 68, 0, "INT-099"),
            (100 - 68, 2, "ABCD"),
            (101 - 68, 0, "INT-103"),
            (102 - 68, 8, "022/quota-disabled.md"),
            (103 - 68, 9, "已复验关闭"),
            (104 - 68, 2, "A"),
            (104 - 68, 8, "022/README.md"),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                rows = [r.copy() for r in data]
                rows[i][field] = value
                ledger.additions(rows)
