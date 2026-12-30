"""Guard follow-up provenance, batch-specific outcomes and the open issue boundary."""

from collections import Counter
import unittest

from issue_followup import FIELDS, SNAPSHOT, TABLE, batch, receipt, validate


class IssueFollowupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = TABLE.read_text(encoding="utf-8")
        cls.lines = cls.text.splitlines()
        cls.rows = {int(r["编号"][-3:]): r for r in validate(cls.text)}

    def reject(self, number, column, value):
        lines = self.lines.copy()
        cells = lines[number - 42].split("\t")
        cells[FIELDS.index(column)] = value
        lines[number - 42] = "\t".join(cells)
        with self.subTest(issue=number, column=column, value=value):
            with self.assertRaises(ValueError):
                validate("\n".join(lines))

    def test_scope_and_sources(self):
        self.assertEqual(list(self.rows), list(range(43, 49)))
        self.assertEqual(Counter(r["优先级"] for r in self.rows.values()), {"P0": 1, "P1": 2, "P2": 3})
        self.assertEqual(Counter(r["原批次"] for r in self.rows.values()), {"001": 4, "006": 2})
        self.assertEqual({r["状态"] for r in self.rows.values()}, {"未关闭"})
        self.assertEqual(self.rows[43]["首报行"], "143")
        self.assertEqual(self.rows[43]["快照行"], "145")
        self.assertEqual(self.rows[48]["首报提交"], SNAPSHOT)
        self.assertNotEqual(batch("001")[1]["batch"], batch("006")[1]["batch"])

    def test_order_and_safe_fields(self):
        for lines in (self.lines[:-1], self.lines + [self.lines[1]], [self.lines[0], *self.lines[:0:-1]]):
            with self.assertRaises(ValueError):
                validate("\n".join(lines))
        self.reject(43, "复验条件", "")
        self.reject(44, "核查对象", "=1")
        self.reject(45, "最小复现", "分成\t两列")

    def test_first_report_and_open_status(self):
        self.reject(43, "首报行", "145")
        self.reject(43, "快照行", "143")
        self.reject(44, "首报优先级", "P2")
        self.reject(45, "首报提交", SNAPSHOT)
        self.reject(46, "原批次", "001")
        self.reject(47, "责任分支", "feature/rust-rc-backend")
        self.reject(48, "优先级", "P1")
        self.reject(48, "修复提交", SNAPSHOT)
        self.reject(48, "状态", "已关闭")

    def test_inventory_and_linked_detail(self):
        self.reject(43, "F", "F09-002")
        self.reject(43, "W", "W08-124")
        self.reject(46, "接口", "H070|H999")
        self.reject(47, "W", "W18-490|W19-282")
        self.reject(48, "接口", "H045|H067|H086|H088")

    def test_distinct_series_and_selectors(self):
        self.reject(43, "首轮证据", self.rows[43]["首轮证据"].replace("006/", "001/"))
        self.reject(44, "复测证据", self.rows[44]["复测证据"].replace("#attempts", "#pins"))
        self.reject(45, "首轮证据", self.rows[44]["首轮证据"])
        self.reject(46, "首轮证据", self.rows[46]["首轮证据"].split("|", 1)[1])
        self.reject(47, "复测证据", self.rows[47]["复测证据"].replace("#results", "#scripts"))
        self.reject(48, "首轮证据", "001/../goal-flows.jsonl#goalflow-early")
        self.reject(48, "复测证据", self.rows[48]["复测证据"].replace("goal-traces", "goal-retention"))

    def test_preserve_failed_and_unmeasured_cases(self):
        self.reject(43, "首轮A", "006 停扫 1/1")
        self.reject(44, "复测B", self.rows[44]["复测B"].replace("首次对照未取得报告，", ""))
        self.reject(45, "复测C", "001、006 预检与传输合并 8/12")
        self.reject(46, "首轮C", "006 目录先导 6/6、设置先导 6/6")
        self.reject(47, "复测A", "001 分项 0/1，诊断 1/1")
        self.reject(48, "复测C", self.rows[48]["复测C"].split("。")[0])

    def test_draft_loss_is_a_business_failure_even_after_normal_exit(self):
        for number, expected in (("001", {"A", "C"}), ("006", {"C"})):
            rows = receipt(number, "goal-retention.jsonl")
            failed = [r for r in rows if r["case"] == "goalretain-early" and not r["passed"]]
            self.assertEqual({r["group"] for r in failed}, expected)
            self.assertTrue(all(r["exit"] == 0 and r["failure"] == "INT.goal.draft.gap" for r in failed))
        self.reject(48, "复测C", self.rows[48]["复测C"].replace("保稿 0/1", "保稿 1/1"))


if __name__ == "__main__":
    unittest.main()
