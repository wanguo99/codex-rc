"""The retry ledger cannot mask an original failed input or omit another group."""

from copy import deepcopy
import unittest
import joint
from joint_repeat import review
from joint_repeat_summary import TOOL, unique, verify


class RetryIndex(unittest.TestCase):
    def setUp(self):
        self.batch = dict(batch="id", groups={"A": {"run": "alpha"}})
        self.suite = joint.Inputs("prompt-server", "A", ("chromium",), ("desktop",))
        common = dict(
            batch="id",
            run="alpha",
            group="A",
            engine="chromium",
            view="desktop",
            passed=True,
            exit=0,
            assets=True,
            browser="100",
            checks=["ok"],
        )
        self.rows = [dict(common, case=name) for name in ("clients", "prompt-server")]
        self.first = deepcopy(self.rows)
        self.first[1].update(passed=False, exit=1, failure="one", reason="assertion")
        self.report = dict(
            batch="id",
            tool=TOOL,
            sources={"test": "hash"},
            suite="name",
            repeat=self.rows,
            **review(self.first, [], self.rows),
        )

    def check(self):
        return verify("name", self.suite, self.batch, self.first, [], self.report, {"test": "hash"})

    def test_original_outcome(self):
        self.assertEqual(self.check()["compared"][0]["first"], 2)
        self.assertEqual(self.check()["extra"][0]["line"], 1)
        self.assertFalse(self.first[1]["passed"])

    def test_invalid_receipts(self):
        for field, value in (
            ("tool", "old"),
            ("suite", "other"),
            ("sources", {}),
            ("compared", []),
            ("extra", []),
            ("repeat", self.rows[1:]),
            ("repeat", self.rows[::-1]),
        ):
            with self.subTest(field=field):
                original = self.report[field]
                self.report[field] = value
                with self.assertRaises(ValueError):
                    self.check()
                self.report[field] = original

    def test_bad_types(self):
        self.report["extra"][0]["line"] = True
        with self.assertRaises(ValueError):
            self.check()
        with self.assertRaises(ValueError):
            unique([("passed", True), ("passed", False)])

    def test_wrong_execution(self):
        for field, value in (("run", "other"), ("batch", "other"), ("browser", "101"), ("passed", 1)):
            with self.subTest(field=field):
                old = self.rows[0][field]
                self.rows[0][field] = value
                with self.assertRaises(ValueError):
                    self.check()
                self.rows[0][field] = old
