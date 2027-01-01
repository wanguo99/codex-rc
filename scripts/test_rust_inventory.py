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
        cls.queue, states, features, cls.changes = inventory.reconcile()
        cls.summary = inventory.summarize(cls.queue, states, features)

    def test_separate_immutable_p6_10_snapshot(self):
        old, states, features = inventory.scenarios(legacy=True)
        before = inventory.summarize(old, states, features)
        self.assertEqual(list(old), list(self.queue))
        self.assertEqual(before["inventoryCommit"], inventory.LEGACY)
        self.assertEqual(before["productCommit"], inventory.LEGACY_PRODUCT)
        self.assertEqual(before["status"], {"已实现": 937, "部分实现": 5})
        self.assertEqual(before["pendingReview"], 0)
        self.assertEqual(self.summary["inventoryCommit"], inventory.LATEST)
        self.assertEqual(self.summary["productCommit"], inventory.LATEST)
        for key in ("F24-094", "F24-102", "F24-103", "F24-154"):
            self.assertFalse(old[key]["directChecks"])
            self.assertTrue(self.queue[key]["directChecks"])
        for key in ("F24-094", "F24-102", "F24-154"):
            self.assertNotEqual(old[key]["mainAcceptance"], self.queue[key]["mainAcceptance"])
        self.assertEqual(old["F24-103"]["mainAcceptance"], self.queue["F24-103"]["mainAcceptance"])
        with self.assertRaisesRegex(ValueError, "混用清单"):
            inventory.audit_through(old, "P0")

    def test_frozen_initial_review_and_delta(self):
        queue, states, features, changes = inventory.reconcile(baseline="e31dde22")
        self.assertEqual(list(queue), list(self.queue))
        self.assertEqual(inventory.summarize(queue, states, features)["inventoryCommit"], inventory.INITIAL)
        affected = changes["affected"]
        self.assertEqual(len(affected), 31)
        self.assertCountEqual(
            [key for key in affected if key not in changes["changedFeatures"]],
            ["F12-021", "F18-018", "F18-019", "F18-081"],
        )
        self.assertEqual(changes["pending"], [])
        self.assertTrue(all(queue[k]["evidenceInventory"] == inventory.INITIAL for k in affected))
        self.assertEqual(queue["F24-103"]["evidenceInventory"], inventory.INITIAL)
        report = inventory.audit_through(queue, "P6", baseline="e31dde22")
        self.assertEqual(report["statuses"], {"已实现": 937, "部分实现": 5})
        self.assertEqual((report["updates"], report["locations"]), (1109, 3093))
        self.assertEqual(report["batches"]["BASE-06"], 34)
        with self.assertRaisesRegex(ValueError, "混用清单"):
            inventory.audit_through(queue, "P0")

    def test_only_pinned_evidence_clears_pending(self):
        queue, states, features, changes = inventory.reconcile(baseline="315a1e8b")
        summary = inventory.summarize(queue, states, features)
        key = "F24-094"
        self.assertEqual(changes["affected"], [key])
        self.assertEqual(changes["changedFeatures"], [key])
        self.assertEqual(changes["reasons"][key], ["feature.failure", "feature.revision"])
        for field in ("changedInteractions", "changedAcceptance", "directChecks"):
            self.assertEqual(changes[field], [])
        task = queue[key]
        self.assertIn(task["evidenceInventory"], (inventory.INITIAL, inventory.REFRESH))
        expected = [key] if task["evidenceInventory"] == inventory.INITIAL else []
        self.assertEqual(expected, changes["pending"])
        self.assertEqual(len(expected), summary["pendingReview"])
        self.assertEqual([k for k, r in queue.items() if r["status"] == inventory.PENDING], expected)
        self.assertEqual(summary["remaining"], 5 + len(expected))
        self.assertEqual(queue["F24-102"]["evidenceInventory"], inventory.INITIAL)
        # Only the Devtool definition changed. Independent test runner work also renewed F24-103.
        self.assertNotIn("F24-103", changes["affected"])
        self.assertEqual(queue["F24-103"]["evidenceInventory"], inventory.REFRESH)

    def test_rules_keep_prior_evidence_distinct_and_pin_upload_bindings(self):
        queue, _, _, changes = inventory.reconcile(baseline="8e1e7347")
        self.assertEqual(len(changes["affected"]), 26)
        self.assertEqual(len(changes["changedFeatures"]), 37)
        self.assertEqual(len(changes["changedInteractions"]), 52)
        self.assertEqual(set(changes["affected"]) - set(changes["changedFeatures"]), {"F11-032"})
        self.assertEqual(changes["pending"], [])
        self.assertTrue(all(queue[k]["evidenceInventory"] == inventory.RULES for k in changes["affected"]))
        for key in ("F11-023", "F11-024", "F11-030"):
            self.assertEqual(queue[key]["operations"], ["H086", "H101"])
            self.assertEqual(self.queue[key]["operations"], queue[key]["operations"])
        with patch.dict(queue["F11-023"], operations=["H101"]):
            with self.assertRaisesRegex(ValueError, "迁移排期变化"):
                inventory.delta(queue, inventory.RULES)
        report = inventory.audit_through(queue, "P6", baseline="8e1e7347")
        self.assertEqual((report["updates"], report["locations"]), (1164, 3375))
        with self.assertRaisesRegex(ValueError, "混用清单"):
            inventory.audit_through(queue, "P0")

    def test_import_status_requires_fresh_evidence_for_scheduled_owners(self):
        queue, states, features, changes = inventory.reconcile(baseline="100b6b2e")
        summary = inventory.summarize(queue, states, features)
        owners = ["F04-008", "F07-003", "F07-004", "F07-018", "F07-019", "F07-032"]
        self.assertEqual(changes["changedOperations"], ["H079"])
        self.assertEqual(changes["affected"], owners)
        self.assertEqual(changes["reasons"], {key: ["H079.behavior"] for key in owners})
        for field in ("changedFeatures", "changedInteractions", "changedAcceptance", "directChecks"):
            self.assertEqual(changes[field], [])
        pending = [k for k in changes["affected"] if queue[k]["evidenceInventory"] != inventory.MAIN]
        self.assertEqual(pending, changes["pending"])
        self.assertEqual(len(pending), summary["pendingReview"])
        with patch.dict(queue[owners[0]], operations=[]):
            with self.assertRaisesRegex(ValueError, "迁移排期变化"):
                inventory.delta(queue, inventory.MAIN)

    def test_023_acceptance_and_revisions_are_bound_to_both_products(self):
        self.assertEqual(len(self.changes["affected"]), 29)
        self.assertEqual(len(self.changes["changedInteractions"]), 126)
        self.assertEqual(len(self.changes["changedOperations"]), 15)
        self.assertEqual(self.changes["changedFeatures"], self.changes["changedAcceptance"])
        self.assertIn("F14-012", self.changes["affected"])
        self.assertNotIn("F14-012", self.changes["changedFeatures"])
        pending = [
            k for k in self.changes["affected"] if self.queue[k]["evidenceInventory"] != inventory.LATEST
        ]
        self.assertEqual(self.changes["pending"], pending)
        revisions = inventory.revisions_between(inventory.MAIN, inventory.LATEST)
        batch = [r for r in revisions if r["id"] == "H053"]
        self.assertEqual(len(batch), 2)
        for field, wrong in (("commit", batch[1]["commit"]), ("prior", {"behavior": "wrong"})):
            with self.subTest(field=field), patch.dict(batch[0], {field: wrong}):
                with self.assertRaisesRegex(ValueError, "修订来源|验收历史"):
                    inventory.delta(self.queue)

    def test_refresh_cannot_reuse_the_merge_or_an_initial_implementation(self):
        initial = inventory.implementation_commits(inventory.INITIAL_MERGE, inventory.INITIAL_REVIEW)
        following = inventory.implementation_commits(inventory.REFRESH_MERGE, "HEAD")
        self.assertTrue(initial)
        self.assertTrue(initial.isdisjoint(following))
        self.assertNotIn(inventory.REFRESH_MERGE, following)
        self.assertEqual(
            inventory.implementation_commits(inventory.INITIAL_MERGE, inventory.REFRESH_MERGE), initial
        )
        key = "F24-094"
        frozen = {key: inventory.progress_at(inventory.INITIAL_REVIEW)[key]}
        current = deepcopy(frozen)
        updates = current[key]["updates"]
        original = updates[-1]
        self.assertIn(original["commit"], initial)
        proof = original["evidence"] | dict(
            web=inventory.LATEST, reference=inventory.LATEST, result="合成复核"
        )
        review = original | dict(commit="a" * 40, inventoryCommit=inventory.LATEST, evidence=proof)
        updates.append(review)
        revisions = {review["commit"]}
        inventory.check_history(frozen, current)
        inventory.check_reviews(frozen, current, revisions)
        self.assertEqual(inventory.review_status(original, inventory.LATEST, True), inventory.PENDING)
        self.assertEqual(inventory.review_status(review, inventory.LATEST, True), "已实现")
        for field in ("commit", "evidence"):
            with self.subTest(field=field), patch.dict(original, {field: review[field]}):
                with self.assertRaisesRegex(ValueError, "历史记录"):
                    inventory.check_history(frozen, current)
        for change in (
            {"commit": inventory.REFRESH_MERGE},
            {"commit": original["commit"]},
            {"evidence": proof | {"web": inventory.INITIAL}},
            {"evidence": proof | {"reference": inventory.INITIAL}},
        ):
            with self.subTest(change=change), patch.dict(review, change):
                with self.assertRaisesRegex(ValueError, "主线依据"):
                    inventory.check_reviews(frozen, current, revisions)
        with patch.dict(review, inventoryCommit=inventory.INITIAL):
            with self.assertRaisesRegex(ValueError, "清单版本不匹配"):
                inventory.check_history(frozen, current)

    def test_review_rejects_cross_version_and_historical_overwrite(self):
        frozen = {"F": {"updates": [{"commit": inventory.BACKEND}]}}
        proof = {"web": inventory.PRODUCT, "reference": inventory.CATALOG}
        update = dict(commit="a" * 40, evidence=proof, plan={"batch": "BASE-06"})
        current = deepcopy(frozen)
        updates = current["F"]["updates"]
        revisions = {update["commit"]}
        updates.append(update)
        inventory.check_reviews(frozen, current, revisions)
        for change in (
            {"commit": inventory.MAIN},
            {"commit": inventory.BACKEND},
            {"plan": {"batch": "P6-10"}},
            {"evidence": proof | {"web": inventory.LEGACY_PRODUCT}},
            {"evidence": {"web": inventory.PRODUCT}},
            {"evidence": proof | {"reference": inventory.LEGACY}},
            {"supplement": {"web": inventory.PRODUCT}},
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "主线依据"):
                updates[-1] = update | change
                inventory.check_reviews(frozen, current, revisions)
        updates[1:] = [update, update]
        with self.assertRaisesRegex(ValueError, "预演后实现"):
            inventory.check_reviews(frozen, current, revisions)
        updates[0]["commit"] = inventory.MAIN
        with self.assertRaisesRegex(ValueError, "修改了导入"):
            inventory.check_history(frozen, current)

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
            "inventoryCommit": inventory.LEGACY,
            "status": "部分实现",
            "locations": ["rust/src/preferences.rs"],
            "difference": "模拟",
            "remaining": "待核对",
            "evidence": {"method": "静态核对"},
            "plan": {"wave": 8},
        }
        original = {"F21-140": {"updates": [item]}}
        current = deepcopy(original)
        next_update = {**item, "status": "已实现", "inventoryCommit": inventory.CATALOG}
        del next_update["plan"]
        current["F21-140"]["updates"].append(next_update)
        inventory.check_history(original, current)
        with patch.dict(next_update, inventoryCommit=inventory.LEGACY):
            with self.assertRaisesRegex(ValueError, "清单版本不匹配"):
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
        correction = {"commit": earlier, "web": inventory.LEGACY_PRODUCT}

        def resolve(value):
            new = {"commit": "later", "supplement": value}
            return list(inventory.supplemented("F", [old, new], [original]))[0]

        with patch.object(inventory, "git", side_effect=[b"tree", b"tree"]) as git:
            revised = resolve(correction)
            self.assertEqual(revised["evidence"], {"result": "historical", "web": inventory.LEGACY_PRODUCT})
            self.assertEqual(old, original)
            self.assertEqual(
                [call.args for call in git.call_args_list],
                [("rev-parse", earlier + ":frontend"), ("rev-parse", inventory.LEGACY_PRODUCT + ":frontend")],
            )
        with patch.object(inventory, "git", side_effect=[b"other", b"tree"]), self.assertRaises(ValueError):
            resolve(correction)
        for change in ({"web": "b" * 40}, {"web": inventory.PRODUCT}, {"evidence": {"result": "new"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                resolve(correction | change)
        old["evidence"]["web"] = original["evidence"]["web"] = inventory.LEGACY_PRODUCT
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
