"""A Python test name, a source reference and a green current execution are distinct."""

import json
import unittest

from reference_cases import observations, selection
from unit_index import declarations, ids_sha256, observed, python_evidence, reconcile


class IndexTests(unittest.TestCase):
    def test_batch_specific_selection_preserves_earlier_failures(self):
        current = {"python": {"tests": 1011}, "status": "verified"}
        archive = {"suites": {"backend": {"status": "not-run"}}, "separateBackend": current}
        self.assertEqual(python_evidence("B", archive, original=True), current["python"])
        with self.assertRaises(ValueError):
            python_evidence("B", archive, original=False)
        run = {"suites": {"backend": current}}
        self.assertEqual(python_evidence("B", run, original=False), current["python"])
        incomplete = {"suites": {"backend": dict(current, exit=2, status="incomplete")}}
        for group in "CD":
            self.assertEqual(python_evidence(group, incomplete, original=False), current["python"])
            with self.assertRaises(ValueError):
                python_evidence(group, run, original=False)

    def test_duplicate_and_wrong_class_are_rejected(self):
        head = "class TestScope:\n    def test_cached(self): pass\n"
        with self.assertRaisesRegex(ValueError, "Shadowed"):
            declarations(head + "    async def test_cached(self): pass\n", "fixture")
        names = declarations(head, "fixture")
        self.assertEqual(names, {"fixture.TestScope.test_cached": "tests/fixture.py:2"})
        entry = dict(tests=1, idsSha256=ids_sha256(list(names)), skipped=0, skippedIdsSha256=ids_sha256([]))
        self.assertEqual(observed("fixture", names, entry), set())
        with self.assertRaisesRegex(ValueError, "module IDs"):
            observed("fixture", declarations(head.replace("TestScope", "TestOther"), "fixture"), entry)
        with self.assertRaisesRegex(ValueError, "skip IDs"):
            observed("fixture", names, dict(entry, skippedIdsSha256=entry["idsSha256"]))

    def test_name_changes_do_not_reassign_old_ids(self):
        unit = {"retired": "U0001", "inactive": "U0002"}
        web = {"retired": "Y001", "outside": "Y002"}
        rows = reconcile(
            unit, web, {"retired": {"F01-001"}}, {"replacement": "site", "inactive": "site"}, {"inactive"}
        )
        by_key = {r[2]: r for r in rows}
        self.assertEqual(by_key["retired"][4:6], ["仅历史名称", ["F01-001"]])
        self.assertEqual(by_key["replacement"][:2], [None, None])
        self.assertEqual(by_key["replacement"][5], [])
        self.assertEqual(by_key["outside"][4], "独立脚本")
        self.assertEqual(by_key["inactive"][4], "跳过")

    def test_archived_selection_is_closed_and_requires_individual_results(self):
        ids = {f"route_checks.TestCase.test_{i}": f"Y{i:03d}" for i in range(1, 20)}
        selected = selection({**ids, "unrelated.Test.test_later": "Y020"})
        self.assertEqual(selected, ids)
        with self.assertRaises(ValueError):
            selection(dict(list(ids.items())[1:]))
        values = dict.fromkeys(ids, "ok")
        record = "INTEGRATION-Y " + json.dumps(values)
        self.assertEqual(observations(record, 0, ids), dict.fromkeys(ids.values(), "ok"))
        for invalid in (
            record + "\n" + record,
            "ok",
            record.replace("test_1", "wrong"),
            record.replace('"ok"', '"incomplete"'),
        ):
            with self.assertRaises(ValueError):
                observations(invalid, 0, ids)
        with self.assertRaisesRegex(ValueError, "status"):
            observations(record, 1, ids)
        mixed = observations(record.replace('"ok"', '"error"', 1), 1, ids)
        self.assertEqual(mixed["Y001"], "error")
        self.assertEqual(mixed["Y002"], "ok")


if __name__ == "__main__":
    unittest.main()
