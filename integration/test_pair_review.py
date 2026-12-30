"""Cross-check the published pair matrix and its evidence pointers without product execution."""

from collections import Counter
from contextlib import redirect_stdout
from itertools import product
from pathlib import Path
import io
import json
import tempfile
import unittest

from batch import ROOT
from observations import field
import pair_review as review


def item(group, case, name="original", profile=2):
    return review.Entry(
        name + ".jsonl", 1, profile, dict(group=group, case=case, view="touch", engine="webkit"), "通过"
    )


class PairTests(unittest.TestCase):
    def test_no_observation_is_not_success_or_failure(self):
        values = ("通过", "超时", None)
        pairs = {(a, b): review.result(a, b) for a, b in product(values, repeat=2)}
        self.assertEqual(len(set(pairs.values())), 9)
        self.assertEqual(pairs[None, None], "均未测")
        self.assertEqual(pairs["超时", None], "仅左未过右未测")
        self.assertEqual(pairs[None, "超时"], "左未测仅右未过")
        for state in review.STATES[1:]:
            self.assertEqual(review.result("通过", state), "右未通过")
            self.assertEqual(review.result(state, "通过"), "左未通过")
            self.assertEqual(review.result(state, state), "均未通过")
        with self.assertRaises(ValueError):
            review.result("未测", None)

    def test_reject_false_repeat(self):
        first = item("A", "retention")
        for second in (item("B", "retention", "retry"), item("A", "uploads", "retry"), first):
            with self.assertRaises(ValueError):
                review.relation(first, second, "复测")
        with self.assertRaises(ValueError):
            review.relation(item("A", "clients"), item("A", "clients", "retry"), "复测")

    def test_later_batch_does_not_inherit_001_roles(self):
        first = item("B", "uploads", "core")
        other = item("B", "uploads", "control", 3)
        data = {r.location: r for r in [other, first]}
        for batch in ("007", "010"):
            self.assertEqual(
                review.associations(batch, data, {"core.jsonl"}), [(first, other, "正式与附加同名")]
            )
            self.assertEqual(review.associations(batch, data, {}), [(other, first, "同名另收")])
        with self.assertRaises(ValueError):
            review.report("007", ROOT / "draft-only-test", draft=True)

    def test_missing_or_corrupt_joint_input_rejected(self):
        original = item("A", "retention")
        scope = {original.file: {original.key}}
        records = [original.row]
        self.assertEqual(review.check_scope({original.file: records}, scope, False), [])
        self.assertEqual(review.check_scope({"repeat.jsonl": records}, scope, True), [original.file])
        with self.assertRaises(ValueError):
            review.check_scope({"repeat.jsonl": records}, scope, False)
        for altered in [records * 2, [], [original.row | dict(group="B")]]:
            with self.assertRaises(ValueError):
                review.check_scope({original.file: altered}, scope, True)


class Published(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td, redirect_stdout(io.StringIO()):
            out = Path(td) / "reports"
            cls.summary = review.report("001", out)
            cls.tables = {n.removesuffix(".tsv"): review.tsv(out / n) for n in cls.summary["tables"]}
        cls.failed = {r["原行"]: r for r in cls.tables["exceptions"]}
        cls.links = cls.tables["links"]
        cls.profiles = review.tsv(ROOT / "docs/comparison/001/pairs/profiles.tsv")

    def test_counts_and_profiles(self):
        self.assertEqual((self.summary["uniqueRawPointers"], self.summary["profiles"]), (4001, 1108))
        self.assertEqual((len(self.tables["clients"]), len(self.tables["cases"])), (178, 930))
        self.assertEqual({r["场景"] for r in self.tables["clients"]}, {"clients"})
        self.assertNotIn("clients", {r["场景"] for r in self.tables["cases"]})
        self.assertEqual(
            Counter(r["组"] for r in self.failed.values()), {"A": 121, "B": 14, "C": 151, "D": 72}
        )
        pairs = {r["配对"]: r for r in self.tables["pairs"] if (r["范围"], r["类别"]) == ("全部", "场景")}
        self.assertEqual([int(pairs[p]["双侧"]) for p in review.PAIRS], [818, 839, 822, 818, 833, 854])
        self.assertEqual([int(pairs[p]["均通过"]) for p in review.PAIRS], [709, 666, 651, 670, 759, 702])
        self.assertEqual([int(pairs[p]["双侧有未通过"]) for p in review.PAIRS], [109, 173, 171, 148, 74, 152])

    def test_inverse_paths_for_every_row(self):
        seen = set()
        bindings = Counter()
        for file in ("cases", "clients"):
            for i, r in enumerate(self.tables[file], 2):
                profile = self.profiles[int(r["profiles行"]) - 2]
                self.assertEqual(
                    [r[k] for k in ("来源", "场景", "内核", "视口")],
                    [profile[k] for k in ("来源", "场景", "内核", "视口")],
                )
                for g in review.ORDER:
                    number = r[g + "行"]
                    self.assertEqual(number, profile[g + "行"])
                    self.assertEqual(r[g + "结果"], profile[g + "结果"])
                    if number == "—":
                        self.assertEqual((r[g + "异常行"], r[g + "关联行"]), ("—", "—"))
                        continue
                    key = r["来源"] + ":" + number
                    self.assertNotIn(key, seen)
                    seen.add(key)
                    if key in self.failed:
                        match = self.tables["exceptions"][int(r[g + "异常行"]) - 2]
                        self.assertEqual(
                            (match["原行"], match["对照行"], match["关联行"]),
                            (key, f"{file}.tsv:{i}", r[g + "关联行"]),
                        )
                    else:
                        self.assertEqual(r[g + "异常行"], "—")
                    for link in field(r[g + "关联行"]):
                        bindings[link] += 1
                        other = self.links[int(link) - 2]
                        self.assertEqual(other["组"], g)
                        part = "一" if other["原行一"] == key else "二"
                        self.assertEqual(
                            (other["原行" + part], other["结果" + part], other["异常行" + part]),
                            (key, r[g + "结果"], r[g + "异常行"]),
                        )
        self.assertEqual(len(seen), 4001)
        self.assertEqual(bindings, Counter({str(i): 2 for i in range(2, len(self.links) + 2)}))

    def test_original_first_even_when_name_sorts_later(self):
        b = self.failed["core.jsonl:44"]
        self.assertEqual((b["问题范围"], b["标签"], b["已达数"]), ("INT-008", "W16-229", "52"))
        link = self.links[int(b["关联行"]) - 2]
        self.assertEqual(
            (link["关系"], link["原行一"], link["原行二"], link["结果二"]),
            ("复测", "core.jsonl:44", "control.jsonl:7", "通过"),
        )
        self.assertEqual(self.failed["other.jsonl:95"]["问题范围"], "INT-029")
        self.assertEqual(self.failed["core.jsonl:79"]["问题范围"], "INT-007")
        self.assertEqual(self.failed["core.jsonl:13"]["问题范围"], "INT-006")

    def test_pins_and_goal_scope_not_joined_by_label(self):
        for n, kind in ((34, "断言"), (36, "夹具或报告")):
            row = self.failed[f"retention.jsonl:{n}"]
            self.assertEqual((row["问题范围"], row["结果"]), ("—", kind))
            link = self.links[int(row["关联行"]) - 2]
            self.assertEqual((link["关系"], link["结果二"]), ("复测", "通过"))
        self.assertEqual(self.failed["retention.jsonl:36"]["标签已达"], "是")
        self.assertEqual(self.failed["retention.jsonl:55"]["问题范围"], "INT-021")
        rows = [r for r in self.failed.values() if r["问题范围"] == "INT-044"]
        self.assertEqual(len(rows), 12)
        for r in rows:
            self.assertEqual((r["场景"], r["脚本行"], r["标签已达"]), ("goalcheck-permission", "116", "是"))
            link = self.links[int(r["关联行"]) - 2]
            self.assertEqual((link["关系"], link["场景二"]), ("撤下观察", "goalcheck-dismissed"))
        self.assertEqual(self.failed["goal-flows-other.jsonl:124"]["问题范围"], "—")
        self.assertEqual(self.failed["extended.jsonl:57"]["问题范围"], "INT-047")
        self.assertEqual(self.failed["core.jsonl:4"]["问题范围"], "INT-002")

    def test_unverified_and_zero_exit_gap_stay_in_denominator(self):
        self.assertEqual(self.failed["extended.jsonl:212"]["资源已核"], "否")
        gaps = [r for r in self.failed.values() if r["结果"] == "已复现差距"]
        self.assertEqual(len(gaps), 4)
        self.assertEqual({r["退出"] for r in gaps}, {"0"})
        self.assertEqual({r["问题范围"] for r in gaps}, {"INT-001", "INT-048"})
        self.assertEqual(
            list(self.summary["identicalFiles"].values()),
            [["extended-firefox-recheck.jsonl", "recheck-catalog.jsonl"]],
        )

    def test_duplicate_public_rows_do_not_change_failed_first(self):
        same = {"extended-firefox-recheck.jsonl:1", "recheck-catalog.jsonl:1", "touch-reread-D.jsonl:2"}
        matches = [r for r in self.links if {r["原行一"], r["原行二"]} <= same]
        self.assertEqual(len(matches), 3)
        self.assertTrue(all(r["两行公开字段相同"] == "是" and r["关系"] == "同名另收" for r in matches))
        self.assertEqual(self.failed["extended-other.jsonl:802"]["结果"], "超时")

    def test_wrong_group_index_cannot_point_at_neighbor(self):
        ac = ROOT / "docs/acceptance/001"
        r = self.profiles[0].copy()
        file = r["来源"]
        lines = (ac / file).read_bytes().splitlines()
        records = {file: [json.loads(lines[int(r[g + "行"]) - 1]) for g in "AC"]}
        r.update(A行="1", C行="2")
        self.assertEqual(len(review.entries(review.checked(ac / "matrix.json"), records, [r])[0]), 2)
        for bad in ({"A行": r["C行"]}, {"A结果": "断言"}, {"B行": "1"}, {"未通过组": "A"}):
            with self.assertRaises(ValueError):
                review.entries(review.checked(ac / "matrix.json"), records, [r | bad])


if __name__ == "__main__":
    unittest.main()
