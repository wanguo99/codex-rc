"""Only allow the closed set of non-identifying migration receipts."""

from itertools import product
import json
from pathlib import Path
import unittest

from personal_lab import BE, CASES, EXPECTED_ROWS, review, safe_record


class Personal(unittest.TestCase):
    def test_complete_personal_exports_use_each_batch_and_both_binaries(self):
        tools = Path(__file__).resolve().parent
        for number in ("001", "007"):
            folder = tools.parent / "docs/acceptance" / number
            pins = json.loads((tools / "batches" / (number + ".json")).read_bytes())
            review(folder, pins)
            matrix = json.loads((folder / "matrix.json").read_bytes())
            report = json.loads((folder / "personal.json").read_bytes())
            cases = report.pop("cases")
            self.assertEqual(report, dict(batch=matrix["batch"], source=pins["main"], rust=pins[BE]))
            self.assertEqual([(row["group"], row["case"]) for row in cases], list(product("CD", CASES)))
            for row in cases:
                group, name = row.pop("group"), row.pop("case")
                proof = matrix["groups"][group]
                with self.subTest(number=number, group=group, case=name):
                    self.assertEqual(row.pop("run"), proof["run"])
                    self.assertEqual(row.pop("binary"), proof["binarySha256"])
                    self.assertRegex(row.pop("log"), r"^[0-9a-f]{64}$")
                    self.assertIs(row.pop("passed"), True)
                    self.assertEqual(row.pop("exit"), 0)
                    self.assertEqual(safe_record(name, row), row)

    def test_copy_checks_all_ten_tables_and_session_invalidation(self):
        copy = dict(sessions=[2, 0], revision=6, rows=EXPECTED_ROWS)
        self.assertEqual(sum(safe_record("copy", copy)["rows"].values()), 16)
        for changes in [
            dict(sessions=[2, 2]),
            dict(revision=5),
            dict(user="fixture"),
            dict(rows=EXPECTED_ROWS | {"reading": 1}),
            dict(rows=EXPECTED_ROWS | {"thread_plans": True}),
        ]:
            with self.subTest(change=changes), self.assertRaises(ValueError):
                safe_record("copy", copy | changes)

    def test_interrupted_run_requires_isolated_retry(self):
        data = dict(stagingLeft=2, freshDestinationIsolated=True)
        self.assertEqual(safe_record("interrupt", data), data)
        for wrong in ({"stagingLeft": -1}, {"path": "private"}, {"freshDestinationIsolated": False}):
            with self.assertRaises(ValueError):
                safe_record("interrupt", data | wrong)
        for name, body in (
            ("corrupt", {"refused": False}),
            ("future", {"refused": 1}),
            ("unknown", {"refused": True}),
        ):
            with self.assertRaises(ValueError):
                safe_record(name, body)


if __name__ == "__main__":
    unittest.main()
