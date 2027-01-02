"""Ensure frozen source references and runtime evidence remain distinct."""

import unittest
from unittest.mock import patch

import fe11_locations
from fe11_baseline import BASE, INVENTORY, check_range, check_updates, index, pair_scope
from fe11_locations import independent_locations, interaction_locations


class FE11InventoryTests(unittest.TestCase):
    def test_duplicate_identifier(self):
        with self.assertRaises(ValueError):
            index([{"id": "W01-001"}, {"id": "W01-001"}])

    def test_static_location_requires_a_reviewed_symbol(self):
        features = {"F02-032": {"frontend": ["old"]}, "F02-033": {"frontend": []}}
        with patch.object(fe11_locations, "INDEPENDENT", {"F02-032": "src/login.ts#function remember("}):
            self.assertEqual(
                independent_locations(features, features, lambda _: ["// test", "function remember() {}"]),
                {"F02-032": "frontend/src/login.ts:2"},
            )
            with self.assertRaisesRegex(ValueError, "Missing FE11 anchor"):
                independent_locations(features, features, lambda _: ["function unrelated() {}"])
            features["F02-033"]["frontend"] = ["another"]
            with self.assertRaisesRegex(ValueError, "F02-033"):
                independent_locations(features, features, lambda _: ["function remember() {}"])

    def test_do_not_infer_a_successor_by_basename(self):
        with self.assertRaisesRegex(ValueError, "Review missing"):
            interaction_locations(
                "W24-205",
                [],
                ["frontend/src/other/TerminalPane.vue"],
                {"frontend/src/features/terminal/TerminalPane.vue"},
            )

    def test_split_adapter_uses_direct_operation(self):
        old = ["frontend/src/adapters/apiV2.ts"]
        read = "frontend/src/adapters/v2/tasks.ts"
        submit = "frontend/src/adapters/v2/commands.ts"
        self.assertEqual(interaction_locations("W19-090", ["H084"], old, {read, submit}), [read])
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            interaction_locations("W19-090", ["H084"], old, {submit})
        with self.assertRaisesRegex(ValueError, "H999"):
            interaction_locations("W19-090", ["H999"], old, {read, submit})

    def test_historical_source_ranges(self):
        with (
            patch("fe11_baseline.tree", return_value={"demo.ts": "abc"}),
            patch("fe11_baseline.lines", return_value=["first", "last"]),
        ):
            check_range(BASE, "demo.ts:1-2")
            for ref in ["missing.ts:1", "demo.ts:0", "demo.ts:2-1", "demo.ts:1-3"]:
                with self.subTest(ref=ref), self.assertRaises(ValueError):
                    check_range(BASE, ref)

    def test_service_observation_is_bound_to_build(self):
        update = {
            "commit": "new",
            "evidence": {
                "stage": "FE10.7",
                "observed": {"rust": ["chromium"], "python": ["chromium"]},
                "references": ["a", "b"],
            },
        }
        data = {"a": ("new", "python", {"chromium"}), "b": ("old", "rust", {"chromium"})}
        result = pair_scope("W04-022", update, data)
        self.assertEqual(result["atRecordedCommit"], ["python"])
        self.assertEqual(result["otherBuildOnly"], ["rust"])
        update["evidence"]["observed"]["python"].append("webkit")
        with self.assertRaisesRegex(ValueError, "Missing service"):
            pair_scope("W04-022", update, data)

    def test_earlier_path_remains_visible_and_no_claim_of_service_success(self):

        update = {
            "inventoryCommit": INVENTORY,
            "commit": BASE,
            "locations": ["frontend/src/workspace/TerminalPane.vue"],
            "evidence": {"stage": "FE10.3", "features": ["F22-059"], "observed": {}},
        }
        record = {"features": ["F22-059"], "updates": [update]}
        with patch(
            "fe11_baseline.tree", return_value={"frontend/src/features/terminal/TerminalPane.vue": "abc"}
        ):
            scope, missing, pairs = check_updates("W24-205", record, {})
            self.assertEqual(scope, "none")
            self.assertEqual(pairs, [])
            self.assertEqual(missing, [{"stage": "FE10.3", "commit": BASE, "path": update["locations"][0]}])


if __name__ == "__main__":
    unittest.main()
