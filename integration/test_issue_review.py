"""Exercise the full published issue review and intentional changes to handoff/evidence."""

from collections import Counter
import unittest

import issue_review as review


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = review.issue_index.read(review.PREVIOUS, "docs/issues/review.tsv").decode()
        cls.rows = review.validate_original(cls.text)

    def test_scope(self):
        self.assertEqual([r["编号"] for r in self.rows], [f"INT-{i:03}" for i in range(1, 68)])
        self.assertEqual(Counter(r["优先级"] for r in self.rows), {"P0": 4, "P1": 15, "P2": 48})

        def select(verdict):
            return [r["编号"][-3:] for r in self.rows if r["本轮判断"] == verdict]

        self.assertEqual(select("阻塞收录"), ["006", "016", "018", "024", "025", "048", "054", "055"])
        self.assertEqual(select("专项通过"), ["056", "062", "063", "065"])
        self.assertTrue(all(r["问题状态"] == "未关闭" for r in self.rows))

    def test_links(self):
        entries = [r["007至010线索"] for r in self.rows if r["007至010线索"] != "—"]
        self.assertEqual(len(entries), 34)
        self.assertEqual(
            sorted(int(link.split("@")[1]) for ref in entries for link in ref.split("|")), list(range(2, 87))
        )
        self.assertEqual(
            [self.rows[i - 1]["交接表行"] for i in (1, 43, 49, 52)],
            [f"{name}.tsv#2" for name in ("initial", "followup", "handoff", "additional")],
        )

    def test_do_not_lose_old_outcomes(self):
        lines = self.text.splitlines()
        for case in (lines[:-1], [*lines, lines[-1]], [lines[0], *reversed(lines[1:])]):
            with self.assertRaises(ValueError):
                review.validate_original("\n".join(case) + "\n")

    def test_reject_unsupported_dispositions(self):
        for n, field, value in (
            (1, "007至010线索", "—"),
            (3, "交接表行", "initial.tsv#3"),
            (6, "本轮判断", "未再现"),
            (13, "本轮判断", "专项通过"),
            (16, "责任分支", "main"),
            (18, "问题状态", "已关闭"),
            (35, "最新观察", "=1"),
            (55, "最新观察", "全部通过"),
            (65, "修复提交", "未交付"),
            (66, "本轮证据", "docs/acceptance/015/../014/README.md"),
        ):
            lines = self.text.splitlines()
            cells = lines[n].split("\t")
            cells[review.FIELDS.index(field)] = value
            lines[n] = "\t".join(cells)
            with self.subTest(number=n, field=field), self.assertRaises(ValueError):
                review.validate_original("\n".join(lines) + "\n")

    def test_non_repository_evidence(self):
        for path in (
            "../other.json",
            "/tmp/other.json",
            "docs/acceptance/015//README.md",
            "docs/issues/additional.tsv",
            "docs/acceptance/015/../../integration/batch.py",
        ):
            with self.assertRaises(ValueError):
                review.evidence(path)


class Recheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = review.TABLE.read_text(encoding="utf-8")
        cls.rows = review.validate(cls.text)

    def test_fixed_outcomes(self):
        closed = [r["编号"] for r in self.rows if r["问题状态"] == "已关闭"]
        self.assertEqual(closed, [f"INT-{n:03}" for n in (6, 13, 24, 25, 48, 54, 55)])
        self.assertEqual(self.rows[15]["问题状态"], "待裁决")
        self.assertEqual(self.rows[17]["问题状态"], "环境阻塞")
        self.assertEqual(sum(r["问题状态"] == "未关闭" for r in self.rows), 58)

    def test_preserve_scope_and_first_failure(self):
        for n, field, value in (
            (3, "本轮判断", "复验通过"),
            (6, "本轮证据", "docs/acceptance/017/prompt-startup.jsonl"),
            (13, "修复提交", "未交付"),
            (16, "问题状态", "已关闭"),
            (18, "问题状态", "已关闭"),
            (25, "责任分支", "main"),
            (54, "本轮证据", self.rows[53]["本轮证据"] + "|docs/acceptance/015/upload.md"),
            (55, "本轮证据", self.rows[54]["本轮证据"].replace("017/upload", "016/upload")),
        ):
            lines = self.text.splitlines()
            cells = lines[n].split("\t")
            cells[review.FIELDS.index(field)] = value
            lines[n] = "\t".join(cells)
            with self.subTest(number=n, field=field), self.assertRaises(ValueError):
                review.validate("\n".join(lines) + "\n")
