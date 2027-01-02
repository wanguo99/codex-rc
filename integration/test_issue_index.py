"""Protect first reports and preserve the distinction between evidence, retests and closure."""

from collections import Counter
import unittest

from issue_index import FIELDS, TABLE, declared, reports, validate


class IssueIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = TABLE.read_text(encoding="utf-8")
        cls.lines = cls.text.splitlines()
        cls.rows = validate(cls.text)

    def changed(self, number, column, value):
        lines = self.lines.copy()
        cells = lines[number].split("\t")
        cells[FIELDS.index(column)] = value
        lines[number] = "\t".join(cells)
        return "\n".join(lines)

    def reject(self, number, column, value):
        with self.subTest(issue=number, column=column, value=value):
            with self.assertRaises(ValueError):
                validate(self.changed(number, column, value))

    def test_historical_scope(self):
        self.assertEqual(len(self.rows), 42)
        self.assertEqual(Counter(r["优先级"] for r in self.rows), {"P0": 1, "P1": 13, "P2": 28})
        self.assertEqual(Counter(r["原批次"] for r in self.rows), {"001": 39, "002": 1, "005": 2})
        escalated = [r["编号"] for r in self.rows if r["首报优先级"] != r["优先级"]]
        self.assertEqual(escalated, ["INT-006"])
        self.assertEqual(self.rows[5]["首报优先级"], "P1")
        self.assertEqual(self.rows[5]["优先级"], "P0")
        self.assertIn("6/6", self.rows[39]["首轮D"])
        self.assertIn("1、2", self.rows[39]["复测D"])
        self.assertEqual(self.rows[41]["首轮A"], "同条件单文件未验")

    def test_source_table_and_revisit(self):
        block = "| INT-006 · P0 | F21-034、035 | prompts |\n- **INT-006 · P0 · 复查**"
        self.assertEqual(reports(block)["INT-006"][:2], ("P0", "1"))
        with self.assertRaises(ValueError):
            reports(block.replace("P0 · 复查", "P1 · 复查"))

    def test_mapping_range_and_comparison_boundary(self):
        text = "F03-034～036、038，W19-124/127，H018、023、026，E05，T09。另见 H101。"
        self.assertEqual(
            declared(text),
            {
                "F03-034",
                "F03-035",
                "F03-036",
                "F03-038",
                "W19-124",
                "W19-127",
                "H018",
                "H023",
                "H026",
                "E05",
                "T09",
            },
        )
        self.assertEqual(declared("| INT-001 · P1 | W19-349 | FE13-I004 | H096 |"), {"W19-349"})
        with self.assertRaises(ValueError):
            declared("W03-154～148")

    def test_complete_ordered_unique_rows(self):
        for lines in (
            self.lines[:-1],
            self.lines + [self.lines[1]],
            [self.lines[0], self.lines[2], self.lines[1], *self.lines[3:]],
        ):
            with self.assertRaises(ValueError):
                validate("\n".join(lines))
        self.reject(1, "编号", "INT-002")
        self.reject(2, "复测A", "")
        self.reject(3, "核查对象", "=1")
        self.reject(4, "最小复现", "分成\t两列")

    def test_priority_source_and_delivery(self):
        self.reject(6, "优先级", "P1")
        self.reject(6, "首报优先级", "P0")
        self.reject(6, "首报行", "105")
        self.reject(6, "首报提交", "0" * 40)
        self.reject(6, "快照行", "105")
        self.reject(7, "修复提交", "5f196afc")
        self.reject(8, "责任分支", "feature/other")
        self.reject(9, "归因边界", "已关闭")

    def test_inventory_and_declared_ids(self):
        self.reject(1, "F", "F12-021|F99-999")
        self.reject(3, "W", "W08-119|W08-121")
        self.reject(5, "接口", "H068|H096|H999")
        self.reject(9, "F", "未映射，测试环境")
        self.reject(19, "接口", "不适用，")
        self.reject(26, "接口", "T09|T03|T07|T07")
        self.reject(35, "W", "W19-349")

    def test_batch_and_observations(self):
        self.reject(9, "原批次", "001")
        self.reject(9, "首轮A", "通过")
        self.reject(22, "首轮C", "通过")
        self.reject(22, "首轮证据", "001/core.jsonl#uploads")
        self.reject(28, "复测证据", "未复测")
        self.reject(36, "复测B", "通过")

    def test_machine_evidence_and_references(self):
        self.reject(1, "首轮证据", "001/core.jsonl")
        self.reject(1, "首轮证据", "001/core.jsonl#report")
        self.reject(2, "首轮证据", "001/core.jsonl#coalesced,missing")
        self.reject(7, "首轮证据", "001/../issues/README.md")
        self.reject(8, "复测证据", "001/missing.json")
        self.reject(10, "复测证据", "001/attachments-A.json#web")
        self.reject(13, "首轮证据", "001/service-C.json#attempts/no_such_suite")
        self.reject(24, "首轮证据", "001/browser-gaps.md")


if __name__ == "__main__":
    unittest.main()
