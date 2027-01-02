"""The late handoff keeps published evidence, history, priorities and independent builds intact."""

import json
import unittest

import issue_additional as record


class TestAdditionalIssues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = record.TABLE.read_text(encoding="utf-8")
        cls.data = {r["编号"]: r for r in record.validate(cls.text)}

    def test_numbers_and_product_changes(self):
        self.assertEqual(tuple(self.data), record.SERIES)
        self.assertEqual([k for k, v in self.data.items() if v["优先级"] == "P0"], ["INT-054", "INT-055"])
        self.assertEqual(
            {k: v["修复提交"] for k, v in self.data.items() if v["修复提交"] != "未交付"},
            {
                "INT-054": "11dbc81f",
                "INT-056": "5cf8d78d",
                "INT-062": "dde6a50c",
                "INT-063": "651a2369",
                "INT-065": "465c2539",
            },
        )
        self.assertEqual(self.data["INT-055"]["状态"], "阻塞收录")

    def test_bad_cells(self):
        for field, value in (
            ("首轮A", "未构建"),
            ("编号", "INT-053"),
            ("状态", "已关闭"),
            ("责任分支", "trunk"),
            ("首报行", "1"),
            ("快照行", "1"),
            ("首报提交", record.SNAPSHOT),
            ("优先级", "P3"),
            ("F", "F99-999"),
            ("W", "W99-999"),
            ("接口", "H999"),
            ("复测证据", "001/../007/archive-A/jobs.jsonl"),
            ("归因边界", "=1"),
            ("首轮证据", "007/archive-A/jobs.jsonl#490-501"),
        ):
            lines = self.text.splitlines()
            first = lines[1].split("\t")
            first[record.FIELDS.index(field)] = value
            lines[1] = "\t".join(first)
            with self.subTest(field=field), self.assertRaises(ValueError):
                record.validate("\n".join(lines) + "\n")

    def test_changed_archive_range(self):
        for bad in (
            "001/archive-A/jobs.jsonl#490-500",
            "001/archive-A/jobs.jsonl#",
            "001/matrix.json#490-501",
        ):
            with self.subTest(ref=bad), self.assertRaises(ValueError):
                record.link(bad)

    def test_mislabelled_control(self):
        sample = json.loads(record.published("docs/acceptance/016/reconcile.jsonl").splitlines()[0])
        for field, value in (("batch", "other"), ("run", "other"), ("group", "A"), ("number", "015")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                record.verify_record(sample | {field: value}, "016")

    def test_independent_engineering_and_earlier_service_probe(self):
        first = json.loads(record.published("docs/acceptance/014/engineering-D-first.json"))
        probe = json.loads(record.published("docs/acceptance/014/preflight.json"))
        record.verify_record(first, "014", True)
        record.verify_record(probe, "014", first_preflight=True)
        with self.assertRaises(ValueError):
            record.verify_record(probe, "014")
        with self.assertRaises(ValueError):
            record.verify_record(probe | {"service": "rust"}, "014", first_preflight=True)
        with self.assertRaises(ValueError):
            record.verify_record(first | {"binarySha256": "a" * 64}, "014", True)
        with self.assertRaises(ValueError):
            record.verify_record(first | {"run": record.build("014")[0]["groups"]["D"]["run"]}, "014", True)
