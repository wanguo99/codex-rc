"""D-only requires three explicit successes under exactly the same input."""

import json
import unittest

from batch import ROOT
from four_way import build, summarize


def entry():
    return {
        "来源": "a.jsonl",
        "场景": "q",
        "内核": "webkit",
        "视口": "touch",
        "已测组": "ABCD",
        "A结果": "通过",
        "B结果": "通过",
        "C结果": "通过",
        "D结果": "超时",
        "A行": "10",
        "B行": "15",
        "C行": "31",
        "D行": "65",
        "D异常行": "8",
        "D关联行": "9",
    }


class Patterns(unittest.TestCase):
    def test_missing_group_is_not_a_pass(self):
        base = entry()
        self.assertEqual(summarize([base])["onlyD"][0]["source"]["D"], "65")
        item = {**base, "B结果": "—", "已测组": "ACD"}
        report = summarize([item])
        self.assertEqual(report["excluded"], {"ACD": 1})
        self.assertEqual(report["onlyD"], [])
        self.assertEqual(report["compared"], 0)

    def test_invalid_combinations(self):
        e = entry()
        for sequence in [
            [e, e],
            [{**e, "已测组": "BC"}],
            [{**e, "D结果": "unknown"}],
            [{**e, "D异常行": "—"}],
            [{**e, "A结果": "通过|通过"}],
        ]:
            with self.assertRaises(ValueError):
                summarize(sequence)

    def test_archive_final_status_is_not_first_status(self):
        item = dict(
            输入="q",
            内核="firefox",
            选取组="ABCD",
            A结果="观察",
            B结果="失败|观察",
            C结果="观察",
            D结果="失败|失败",
            A行="1",
            B行="1|20",
            C行="4",
            D行="4|13",
        )
        self.assertEqual(summarize([item], True)["failedGroups"]["D"], 1)
        item["C结果"] = "观察|失败"
        with self.assertRaises(ValueError):
            summarize([item], True)

    def test_published_snapshot(self):
        data = json.loads(json.dumps(build("001")))
        self.assertEqual(data, json.loads((ROOT / "docs/comparison/001/four-way.json").read_bytes()))
        self.assertEqual(data["primary"]["compared"], 818)
        self.assertEqual(data["primary"]["failedGroups"]["none"], 642)
        self.assertEqual(len(data["primary"]["onlyD"]), 6)
        self.assertEqual(len(data["archiveLatest"]["onlyD"]), 8)
