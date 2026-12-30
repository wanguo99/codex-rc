"""Exercise the 27717def handoff with Git snapshots and in-memory counterexamples only."""

from collections import Counter
from copy import deepcopy
import unittest

import issue_handoff as handoff


class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        text = handoff.TABLE.read_text(encoding="utf-8")
        cls.lines = text.splitlines()
        cls.rows = {int(row["编号"][-3:]): row for row in handoff.validate(text)}

    def reject(self, number, column, value):
        lines = self.lines.copy()
        cells = lines[number - 48].split("\t")
        cells[handoff.FIELDS.index(column)] = value
        lines[number - 48] = "\t".join(cells)
        with self.subTest(issue=number, column=column, value=value), self.assertRaises(ValueError):
            handoff.validate("\n".join(lines))

    def test_scope_and_history(self):
        self.assertEqual(list(self.rows), [49, 50, 51])
        self.assertEqual(Counter(r["原批次"] for r in self.rows.values()), {"006": 1, "007": 2})
        self.assertEqual(
            [(r["首报提交"][:8], r["首报行"], r["快照行"]) for r in self.rows.values()],
            [("4a9adfed", "185", "185"), ("ce7d219d", "189", "189"), ("753a7a4c", "191", "191")],
        )
        self.assertTrue(
            all(r["首报优先级"] == r["优先级"] == "P2" and r["状态"] == "未关闭" for r in self.rows.values())
        )
        self.assertNotEqual(
            handoff.batch("006")["groups"]["D"]["run"], handoff.batch("007")["groups"]["D"]["run"]
        )

    def test_order_and_safe_cells(self):
        for lines in (self.lines[:-1], self.lines + [self.lines[1]], [self.lines[0], *self.lines[:0:-1]]):
            with self.assertRaises(ValueError):
                handoff.validate("\n".join(lines))
        self.reject(49, "最小复现", "")
        self.reject(50, "复验条件", "=1")
        self.reject(51, "核查对象", "跨\t列")

    def test_ownership_unresolved_and_inventory(self):
        self.reject(49, "首报提交", handoff.SNAPSHOT)
        self.reject(49, "优先级", "P1")
        self.reject(49, "首报优先级", "P1")
        self.reject(50, "首报行", "191")
        self.reject(51, "快照行", "189")
        self.reject(49, "原批次", "007")
        self.reject(49, "责任分支", handoff.BE)
        self.reject(50, "F", "F21-034|F21-035")
        self.reject(51, "W", "W18-631|W18-770")
        self.reject(49, "接口", "H114|H074|H073")
        self.reject(50, "状态", "已关闭")
        self.reject(51, "修复提交", handoff.SNAPSHOT)
        self.reject(51, "归因边界", "已定位，页面错误")

    def test_reject_mixed_receipts_and_false_counts(self):
        self.reject(49, "首轮证据", "006/order-observation.json#cases")
        self.reject(49, "复测证据", self.rows[49]["复测证据"].replace("007/", "006/"))
        self.reject(50, "首轮证据", self.rows[50]["首轮证据"].replace("prompt-server", "clients"))
        self.reject(50, "复测证据", self.rows[50]["复测证据"].rsplit("|", 1)[0])
        self.reject(51, "复测证据", "007/recovery-AC.json#results|007/reconnect.md")
        self.reject(49, "首轮B", "006 对照 0/1")
        self.reject(49, "复测D", self.rows[49]["复测D"].replace("8/8", "7/8"))
        self.reject(50, "首轮D", self.rows[50]["首轮D"].replace("5/6", "6/6"))
        self.reject(50, "复测C", self.rows[50]["复测C"].replace("均未达后续保存", "后续保存失败"))
        self.reject(50, "原生次数", "原生写入 2 次")
        self.reject(51, "复测A", "007 复测 5/5")
        self.reject(51, "复测B", "007 复测 1/1")

    def test_order_diagnoses_cannot_replace_each_other_or_change_writes(self):
        first = handoff.data("006/order-observation.json")
        with self.assertRaises(ValueError):
            handoff.check_order("007", first)
        for edit in ("workspace", "native", "conflict"):
            changed = deepcopy(first)
            row = changed["cases"][-2]
            self.assertEqual((row["side"], row["case"]), ("Python", "failed"))
            if edit == "native":
                row["nativePassed"] = False
            elif edit == "workspace":
                row["browser"]["visits"][0]["workspace"] = 0
            else:
                row["browser"]["browserH074After"] = 1
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                handoff.check_order("006", changed)

    def test_unobserved_save_and_independent_diagnostic(self):
        rows = deepcopy(handoff.data("007/draft-loss.jsonl"))
        failure = next(row for row in rows if row.get("failure") == "W15-165.followup2")
        failure["followups"] = []
        with self.assertRaises(ValueError):
            handoff.prompt_rows(
                rows, "ABCD", handoff.recovery.ENGINES, handoff.recovery.VIEWS, "prompt-server", initial=True
            )
        for edit in (dict(put=3), dict(editors=1), dict(list=False), dict(methods=["GET", "PUT"])):
            report = deepcopy(handoff.data("007/prompt-followup-01.json"))
            report["observations"][-1]["followups"][-1].update(edit)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                handoff.diagnostic(report)

    def test_boundary_failure_and_five_separate_rechecks(self):
        for edit in ("classify", "remove", "count", "device"):
            report = deepcopy(handoff.data("007/recovery-AC.json"))
            row = next(r for r in report["results"] if r.get("failure") == "FE3.account.scope")
            if edit == "classify":
                row["boundary"] = dict(blocked=1, errors=0, categories=[])
            elif edit == "remove":
                report["boundaryRechecks"].pop()
            elif edit == "count":
                row["responses"] = 1
            else:
                report["boundaryRechecks"][-1]["checks"].pop()
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                handoff.check_recovery("AC", report)


if __name__ == "__main__":
    unittest.main()
