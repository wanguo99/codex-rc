import unittest

from ledger_delta import compare, remaining


class Delta(unittest.TestCase):
    def setUp(self):
        self.head = ["W", "名称", "归属F", "前端记录", "来源提交", "前端证据"]
        self.old = ["W01-001", "页面", "F01-001", "已验证通过", "old", "former"]
        self.new = self.old[:3] + ["部分验证", "new", "frontend-fe13-results.jsonl:1"]
        self.row = dict(
            id=self.new[0], group="B", status=self.new[3], commit="new", kind="direct", remaining="未测触屏"
        )

    def delta(self, new):
        return list(compare([self.head, self.old], [self.head, new]))

    def test_changes_keep_both_sources(self):
        self.assertEqual(self.delta(self.old), [])
        changes = self.delta(self.new)
        self.assertEqual(changes, [self.old[:2] + self.old[-3:] + self.new[-3:]])
        self.assertEqual(remaining(changes, [self.row])[0][-1], "未测触屏")
        self.assertFalse(remaining(self.delta(self.old[:-1] + ["different"]), []))

    def test_reject_changed_binding_or_header(self):
        for idx in (0, 1, 2):
            new = self.new.copy()
            new[idx] += "2"
            with self.assertRaises(ValueError):
                self.delta(new)
        for new in ([self.head], [self.head, self.new[:-1]], [self.head[:-1], self.new]):
            with self.assertRaises(ValueError):
                list(compare([self.head, self.old], new))
        both = [self.head, self.new, self.new]
        with self.assertRaises(ValueError):
            list(compare(both, both))

    def test_mismatched_result_cannot_explain_changed_status(self):
        changes = self.delta(self.new)
        for change in (
            dict(id="W01-002"),
            dict(status="已验证通过"),
            dict(commit="old"),
            dict(kind="mock"),
            dict(remaining=" "),
        ):
            with self.assertRaises(ValueError):
                remaining(changes, [dict(self.row, **change)])
        with self.assertRaises(ValueError):
            remaining(changes, [])
