"""Read-only regression tests for the Rust migration inventory."""

from copy import deepcopy
from graphlib import CycleError
import unittest
from unittest.mock import patch

if __package__:
    from . import rust_inventory as inventory
else:
    import rust_inventory as inventory


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue, states, features = inventory.scenarios()
        cls.summary = inventory.summarize(cls.queue, states, features)

    def test_scope_and_order(self):
        report = self.summary
        self.assertEqual(report["features"], 1442)
        self.assertEqual(report["tasks"], 942)
        self.assertEqual(list(report["priorities"].values()), [154, 136, 110, 123, 147, 150, 122])
        ordered = [r["order"] for r in self.queue.values() if r["order"] is not None]
        self.assertEqual(ordered, list(range(1, 941)))
        for key in ("F21-140", "F21-141"):
            task = self.queue[key]
            self.assertEqual((task["priority"], task["wave"], task["order"]), ("P5", 8, None))
            self.assertEqual(task["operations"], ["E08", "H015", "H016"])
            self.assertIn("W24-794", task["interactions"])

    def test_topology_and_active_interactions(self):
        expected = dict(
            depends=1497,
            internal=1366,
            external=131,
            externalFeatures=56,
            joint=137,
            longestChain=17,
            interactiveFeatures=523,
            interactions=3641,
        )
        for name, value in expected.items():
            self.assertEqual(self.summary[name], value, name)
        self.assertNotIn("W19-346", self.queue["F12-021"]["interactions"])

    def test_p0_scenarios(self):
        report = self.summary["P0"]
        self.assertEqual(list(report["waves"].values()), [22, 40, 22, 37, 23, 6, 3, 1])
        self.assertEqual(report["noDirectChecks"], ["F01-052", "F02-009", "F23-022"])
        self.assertEqual(report["operations"], {"H": 45, "P": 2})
        self.assertEqual(report["interactions"], 402)
        self.assertEqual(report["interactiveFeatures"], 64)
        self.assertEqual((report["internal"], report["external"], report["externalFeatures"]), (162, 37, 16))
        for row in self.queue.values():
            if row["priority"] == "P0":
                self.assertTrue(all(row[k] for k in ("when", "flow", "failure", "accept", "definition")))
                self.assertEqual(bool(row["checks"]), row["directChecks"])

    def test_duplicate_id(self):
        with self.assertRaisesRegex(ValueError, "重复编号"):
            inventory.index([{"id": "F01-003"}] * 2, "test")

    def test_changed_baseline(self):
        with patch.object(inventory, "git", return_value=b"frontend/index.html"):
            with self.assertRaisesRegex(ValueError, "基线变化"):
                inventory.check_baseline()

    def test_append_only_progress(self):
        item = {
            "date": "2026-12-27",
            "commit": inventory.START,
            "inventoryCommit": inventory.CATALOG,
            "status": "部分实现",
            "locations": ["rust/src/preferences.rs"],
            "difference": "模拟",
            "remaining": "待核对",
            "evidence": {"method": "静态核对"},
            "plan": {"wave": 8},
        }
        original = {"F21-140": {"updates": [item]}}
        current = deepcopy(original)
        next_update = {**item, "status": "已实现"}
        del next_update["plan"]
        current["F21-140"]["updates"].append(next_update)
        inventory.check_history(original, current)
        next_update["status"] = "无此状态"
        with self.assertRaisesRegex(ValueError, "未知实施状态"):
            inventory.check_history(original, current)
        current["F21-140"]["updates"].pop(0)
        with self.assertRaisesRegex(ValueError, "修改了导入字段"):
            inventory.check_history(original, current)

    def test_only_identical_archived_web_trees_supply_a_missing_anchor(self):
        earlier = "a" * 40
        old = {"commit": earlier, "plan": {"wave": 2}, "evidence": {"result": "historical"}}
        original = deepcopy(old)
        correction = {"commit": earlier, "web": inventory.PRODUCT}

        def resolve(value):
            new = {"commit": "later", "supplement": value}
            return list(inventory.supplemented("F", [old, new], [original]))[0]

        with patch.object(inventory, "git", side_effect=[b"tree", b"tree"]) as git:
            revised = resolve(correction)
            self.assertEqual(revised["evidence"], {"result": "historical", "web": inventory.PRODUCT})
            self.assertEqual(old, original)
            self.assertEqual(
                [call.args for call in git.call_args_list],
                [("rev-parse", earlier + ":frontend"), ("rev-parse", inventory.PRODUCT + ":frontend")],
            )
        with patch.object(inventory, "git", side_effect=[b"other", b"tree"]), self.assertRaises(ValueError):
            resolve(correction)
        for change in ({"web": "b" * 40}, {"evidence": {"result": "new"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                resolve(correction | change)
        old["evidence"]["web"] = original["evidence"]["web"] = inventory.PRODUCT
        with self.assertRaises(ValueError):
            resolve(correction)

    def test_supplement_preserves_history_and_actual_batch(self):
        old = {
            "commit": "earlier",
            "plan": {"wave": 3, "batch": "P6-03", "depends": ["B"]},
            "locations": ["file.rs"],
        }
        original = deepcopy(old)
        patch = {"commit": "earlier", "wave": 2, "depends": ["A", "B"], "locations": ["file.rs:101-104"]}
        later = {"commit": "later", "supplement": patch}
        revised, latest = inventory.supplemented("F", [old, later], [original])
        self.assertEqual(revised["plan"], {"wave": 2, "batch": "P6-03", "depends": ["A", "B"]})
        self.assertEqual(revised["locations"], ["file.rs:101-104"])
        self.assertEqual(latest, later)
        self.assertEqual(old, original)
        for changes in (
            {"commit": "later"},
            {"status": "已实现"},
            {"locations": ["other.rs:4"]},
            {"locations": []},
            {"locations": ["file.rs"]},
            {"locations": ["file.rs:0"]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                inventory.supplemented("F", [old, {**later, "supplement": {**patch, **changes}}], [original])
        for inputs in (
            [later, old],
            [old, later, {**later, "commit": "again"}],
            [{**old, "extra": 1}, later],
        ):
            with self.assertRaises(ValueError):
                inventory.supplemented("F", inputs, [original])
        stated = {**old, "locations": ["file.rs:4"]}
        with self.assertRaises(ValueError):
            inventory.supplemented("F", [stated, later], [stated])

    def test_p0_evidence_at_recorded_revisions(self):
        report = inventory.audit_through(self.queue, "P0")
        self.assertEqual(report["features"], 154)
        self.assertGreaterEqual(report["updates"], 154)
        self.assertGreaterEqual(report["locations"], report["updates"])
        self.assertEqual(report["updates"], sum(report["batches"].values()))
        self.assertEqual(report["statuses"], self.summary["P0"]["status"])

    def test_audit_rejects_changed_dependency(self):
        broken = deepcopy(next(iter(self.queue.values())))
        broken["depends"].append("F99-999")
        with self.assertRaisesRegex(ValueError, "depends"):
            inventory.audit_through({broken["id"]: broken}, "P0")

    def test_invalid_test_reference(self):
        with self.assertRaisesRegex(ValueError, "测试定位越界"):
            inventory.check_tests({"F": {"checks": ["tests/test_account_tickets.py:999999"]}}, {"F": {}})

    def test_dependency_errors_and_mutual_joint(self):
        rows = {
            "a": dict(priority="P0", wave=1, depends=[], joint=["b"]),
            "b": dict(priority="P0", wave=2, depends=["a"], joint=["a"]),
        }
        self.assertEqual(inventory.dependencies(rows, rows)["joint"], 2)
        rows["a"]["depends"] = ["b"]
        with self.assertRaises(CycleError):
            inventory.dependencies(rows, rows)
        rows["a"]["depends"] = ["missing"]
        with self.assertRaisesRegex(ValueError, "未知编号"):
            inventory.dependencies(rows, rows)
        rows["a"]["depends"] = []
        rows["a"]["wave"] = 2
        with self.assertRaisesRegex(ValueError, "逆序"):
            inventory.dependencies(rows, rows)
        rows["a"]["priority"] = "P4"
        rows["b"]["priority"] = "P5"
        with self.assertRaisesRegex(ValueError, "逆序"):
            inventory.dependencies(rows, rows)


if __name__ == "__main__":
    unittest.main()
