"""Verify branch case selection, version boundaries and duplicate protection."""

import unittest
from collections import Counter

from matrix import index, matrix, validate
from owners import owner


class MatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = matrix()
        cls.by_id = index(cls.rows)

    def test_all_active(self):
        validate(self.rows)
        self.assertNotIn("W19-346", self.by_id)
        for suffix in ("772", "773", "774"):
            self.assertIn("W19-" + suffix, self.by_id)
        self.assertEqual(
            Counter(r["baseline"]["scope"] for r in self.rows if r["baseline"]["verdict"] == "部分验证"),
            {"浏览器断言": 134, "浏览器条件": 130, "主线增量核对": 44},
        )

    def test_duplicates_and_unknown(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            index([{"id": "W01-001"}] * 2)
        with self.assertRaisesRegex(ValueError, "Assign"):
            owner("W01-032", {})

    def test_operations_and_rust(self):
        self.assertEqual(
            Counter((bool(r["transport"]), bool(r["requires"])) for r in self.rows),
            {(True, True): 2754, (False, True): 2790, (True, False): 52, (False, False): 1556},
        )
        order = self.by_id["W09-106"]
        self.assertIn("H114", order["transport"])
        self.assertEqual(order["rust"]["H114"], "未注册")
        self.assertIn("H016", self.by_id["W24-786"]["priority"])
        self.assertEqual(self.by_id["W23-206"]["owner"], "FE9.2")
        self.assertEqual(self.by_id["W23-073"]["rust"]["terminal"], "未启用")

    def test_priority(self):
        reasons = Counter(k for r in self.rows for k in r["priority"])
        self.assertEqual(
            {k: reasons[k] for k in ["delta", "review", "paired", "H016", "H114"]},
            {"delta": 44, "review": 7, "paired": 12, "H016": 164, "H114": 46},
        )
        self.assertIn("OBS-03", self.by_id["W12-065"]["priority"])

    def test_evidence_batches(self):
        self.assertFalse(self.by_id["W24-785"]["baseline"]["references"])
        self.assertEqual(self.by_id["W01-001"]["baseline"]["references"]["V5385"][0], "断言")
        for row in self.rows:
            if row["baseline"]["scope"] == "浏览器条件":
                self.assertNotIn("断言", [v[0] for v in row["baseline"]["references"].values()])


if __name__ == "__main__":
    unittest.main()
