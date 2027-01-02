"""Verify FE13 source selection without requiring Git in a CI source export."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe11_snapshot as frozen
import fe13_inventory as review
from fe13_lab import inputs
from fe13_mapping_inventory import historical_reference, records
from matrix import BOOK


class FrozenInventory(unittest.TestCase):
    def test_history_survives_a_build16_merge_without_git(self):
        with patch("fe13_inventory.subprocess.check_output", side_effect=AssertionError("no Git")):
            current = review.inventory_commit(BOOK)
            original = review.previous_tables(BOOK)
            self.assertEqual(frozen.digest(original.items()), frozen.LIVE_TABLES)
            self.assertEqual(frozen.digest(review.history_tables(BOOK).items()), frozen.TABLES)
            definition = next(r for r in records("interactions/W18.jsonl") if r["id"] == "W18-565")
            self.assertIn("frontend/tests/workspace/accessible-controls.mjs:127-134", definition["checks"])
            verdict = next(r for r in records("acceptance/feature.jsonl") if r["id"] == "F24-102")
            self.assertEqual(verdict["verdict"], "仅静态核对")
            changed = review.coverage_changes(BOOK)
            self.assertIn("W18-565", changed)
            expected = {
                review.BUILD16: 103,
                review.MATRIX: 103,
                review.DEVTOOL: 103,
                review.RULES: 190,
                review.FIXES: 190,
                review.BOUNDARIES: 203,
                review.WORKSPACE: 332,
                review.TOUCH: 332,
                review.PROMPTS: 333,
                review.FOUR_BUILDS: 333,
                review.CONTROL_RECOVERY: 333,
                review.DEPENDENCIES: 333,
                review.PATCH_UPDATE: 349,
                review.SSH_ROLES: 364,
            }
            if current in expected:
                self.assertEqual(len(changed), expected[current])
                source = (BOOK / "acceptance/feature.jsonl").read_bytes().splitlines()
                self.assertEqual(
                    next(r for r in map(json.loads, source) if r["id"] == "F24-102")["verdict"], "部分验证"
                )
                self.assertIn("F24-102", changed)
            else:
                self.assertEqual(current, frozen.CURRENT)
                self.assertEqual(len(changed), 82)

    def restore_workspace(self, tables):
        path = "interactions/W20.jsonl"
        changed = tables[path].replace("不等待错误正文".encode(), "等待错误正文".encode())
        with self.assertRaisesRegex(ValueError, "Different 019/023"):
            review._boundaries_inverse(tables | {path: changed}, review.WORKSPACE)
        with self.assertRaisesRegex(ValueError, "Different 019/023"):
            review._boundaries_inverse(tables, review.BOUNDARIES)
        restored = review._boundaries_inverse(tables, review.WORKSPACE)
        self.assertEqual(frozen.digest(restored.items()), review.BOUNDARIES_TABLES)
        for name, line, field, marker in (
            ("contracts/web.jsonl", 64, "behavior", "从首次发起业务读取计时"),
            (path, 64, "result", "不等待错误正文"),
            ("contracts/web.jsonl", 6, "behavior", "同修订成功均不能替代保存回执"),
        ):
            latest, earlier = (json.loads(data[name].splitlines()[line - 1]) for data in (tables, restored))
            self.assertIn(marker, latest[field])
            self.assertNotIn(marker, earlier[field])
        latest, earlier = (
            next(
                r
                for r in map(json.loads, data["acceptance/interaction.jsonl"].splitlines())
                if r["id"] == "W20-064"
            )
            for data in (tables, restored)
        )
        self.assertEqual(latest["previous"], earlier)
        self.assertEqual(latest["revision"], review.WORKSPACE_PRODUCT)
        self.assertEqual(earlier["revision"], review.BOUNDARIES_PRODUCT)
        return restored

    def restore_four_builds(self, tables):
        restored = review._boundaries_inverse(tables, review.FOUR_BUILDS)
        self.assertEqual(frozen.digest(restored.items()), review.PROMPTS_TABLES)
        for name in ("features/F24", "acceptance/feature", "mappings/independent", "changes/verification"):
            path = name + ".jsonl"
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Different four builds"):
                review._boundaries_inverse(tables | {path: restored[path]}, review.FOUR_BUILDS)
        for name in ("features/F24", "acceptance/feature", "mappings/independent"):
            path = name + ".jsonl"
            current, previous = (
                {r["id"]: r for r in map(json.loads, data[path].splitlines())} for data in (tables, restored)
            )
            changed = {key for key in current if current[key] != previous[key]}
            self.assertEqual(changed, {"F24-094", "F24-103", "F24-156"})
            if name == "acceptance/feature":
                for key in changed:
                    self.assertEqual(current[key]["previous"], previous[key])
                    self.assertEqual(current[key]["verdict"], previous[key]["verdict"])
                    self.assertEqual(current[key]["revision"], review.FOUR_BUILDS_PRODUCT)
        return restored

    def restore_prompts(self, tables):
        restored = review._boundaries_inverse(tables, review.PROMPTS)
        self.assertEqual(frozen.digest(restored.items()), review.TOUCH_TABLES)
        for name in ("features/F21", "interactions/W15", "contracts/web", "acceptance/interaction"):
            path = name + ".jsonl"
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Different INT-006"):
                review._boundaries_inverse(tables | {path: restored[path]}, review.PROMPTS)
        evidence = json.loads(tables["changes/verification.jsonl"].splitlines()[-1])
        self.assertEqual(evidence["commit"], review.PROMPTS_PRODUCT)
        self.assertEqual(evidence["items"], ["F21-034", "W15-121", "H042"])
        self.assertEqual(evidence["result"], "部分验证")
        path = "acceptance/interaction.jsonl"
        current, previous = (
            next(r for r in map(json.loads, data[path].splitlines()) if r["id"] == "W15-121")
            for data in (tables, restored)
        )
        self.assertEqual(current["previous"], previous)
        self.assertEqual((current["verdict"], previous["verdict"]), ("部分验证", "已验证通过"))
        return restored

    def restore_patch_update(self, tables):
        restored = review._boundaries_inverse(tables, review.PATCH_UPDATE)
        self.assertEqual(frozen.digest(restored.items()), review.DEPENDENCIES_TABLES)
        for name in ("features/F24", "interactions/W24", "contracts/web", "changes/verification"):
            path = name + ".jsonl"
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(ValueError, "Different managed patch update"),
            ):
                review._boundaries_inverse(tables | {path: restored[path]}, review.PATCH_UPDATE)
        evidence = list(map(json.loads, tables["changes/verification.jsonl"].splitlines()[-4:]))
        self.assertTrue(all(r["commit"] == review.PATCH_UPDATE_PRODUCT for r in evidence))
        keys = {key for r in evidence for key in r["items"]}
        self.assertEqual(len(keys), 22)
        self.assertEqual({key for key in keys if key.startswith("H")}, {"H006", "H007"})
        self.check_prior_verdicts(tables, restored, keys, review.PATCH_UPDATE_PRODUCT)
        return restored

    def restore_ssh_roles(self, tables):
        restored = review._boundaries_inverse(tables, review.SSH_ROLES)
        self.assertEqual(frozen.digest(restored.items()), review.PATCH_UPDATE_TABLES)
        for name in (
            "features/F05",
            "interactions/W23",
            "contracts/web",
            "mappings/independent",
            "changes/verification",
        ):
            path = name + ".jsonl"
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Different SSH roles"):
                review._boundaries_inverse(tables | {path: restored[path]}, review.SSH_ROLES)
        evidence = list(map(json.loads, tables["changes/verification.jsonl"].splitlines()[-4:]))
        self.assertTrue(all(r["commit"] == review.SSH_ROLES_PRODUCT for r in evidence))
        keys = {key for r in evidence for key in r["items"]}
        self.assertEqual(len(keys), 20)
        self.assertEqual(
            {key for key in keys if key.startswith(("H", "T"))}, {"H030", "H044", "H055", "H075", "T00"}
        )
        self.check_prior_verdicts(tables, restored, keys, review.SSH_ROLES_PRODUCT)
        scopes = "mappings/independent.jsonl"
        current, prior = (
            {r["id"]: r for r in map(json.loads, data[scopes].splitlines())} for data in (tables, restored)
        )
        self.assertEqual({key for key in current if current[key] != prior[key]}, {"F04-009", "F05-029"})
        account = next(
            r
            for r in map(json.loads, tables["acceptance/feature.jsonl"].splitlines())
            if r["id"] == "F05-029"
        )
        self.assertNotIn("unit", account)
        self.assertEqual(account["previous"]["unit"], ["U0864", "U0869"])
        return restored

    def check_prior_verdicts(self, tables, restored, keys, product):
        for name, prefix in (("feature", "F"), ("interaction", "W")):
            path = f"acceptance/{name}.jsonl"
            current, prior = (
                {r["id"]: r for r in map(json.loads, data[path].splitlines())} for data in (tables, restored)
            )
            edited = {key for key in current if current[key] != prior[key]}
            self.assertEqual(edited, {key for key in keys if key.startswith(prefix)})
            for key in edited:
                self.assertEqual(current[key]["previous"], prior[key])
                self.assertEqual(current[key]["revision"], product)

    def test_matrix_recovers_exact_build16_evidence_and_rejects_changed_tables(self):
        tables = {name: (BOOK / name).read_bytes() for name in frozen.names(BOOK)}
        current = review.inventory_commit(BOOK)
        if current == review.SSH_ROLES:
            tables, current = self.restore_ssh_roles(tables), review.PATCH_UPDATE
        if current == review.PATCH_UPDATE:
            tables, current = self.restore_patch_update(tables), review.DEPENDENCIES
        if current == review.DEPENDENCIES:
            restored = review._boundaries_inverse(tables, review.DEPENDENCIES)
            self.assertEqual(frozen.digest(restored.items()), review.FOUR_BUILDS_TABLES)
            for name in ("features/F24", "acceptance/feature", "changes/verification"):
                path = name + ".jsonl"
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Different dependencies"):
                    review._boundaries_inverse(tables | {path: restored[path]}, review.DEPENDENCIES)
            newer, prior = (
                {r["id"]: r for r in map(json.loads, data["acceptance/feature.jsonl"].splitlines())}
                for data in (tables, restored)
            )
            keys = {key for key in newer if newer[key] != prior[key]}
            self.assertEqual(keys, {"F24-094", "F24-103"})
            for key in keys:
                self.assertEqual(newer[key]["previous"], prior[key])
                self.assertEqual(newer[key]["revision"], review.DEPENDENCIES_PRODUCT)
            tables, current = restored, review.CONTROL_RECOVERY
        if current in review.FOUR_BUILD_REVIEWS:
            tables, current = self.restore_four_builds(tables), review.PROMPTS
        if current == review.PROMPTS:
            tables, current = self.restore_prompts(tables), review.TOUCH
        if current == review.TOUCH:
            restored = review._touch_inverse(tables)
            self.assertEqual(frozen.digest(restored.items()), review.WORKSPACE_TABLES)
            for path in ("changes/main-commits.jsonl", "changes/verification.jsonl"):
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Different INT-077"):
                    review._touch_inverse(tables | {path: restored[path]})
            self.assertEqual(
                {name for name in tables if tables[name] != restored[name]},
                {"changes/main-commits.jsonl", "changes/verification.jsonl"},
            )
            evidence = json.loads(tables["changes/verification.jsonl"].splitlines()[-1])
            self.assertEqual(evidence["result"], "部分验证")
            self.assertIn("INT-077", evidence["verification"])
            self.assertEqual(
                evidence["items"], ["F09-024", "F09-065", "W08-120", "W09-110", "W09-112", "H080", "H114"]
            )
            tables, current = restored, review.WORKSPACE
        if current == review.WORKSPACE:
            tables, current = self.restore_workspace(tables), review.BOUNDARIES
        if current == review.BOUNDARIES:
            for path in ("contracts/web.jsonl", "acceptance/interaction.jsonl", "changes/verification.jsonl"):
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Different 019/023"):
                    review._boundaries_inverse(tables | {path: tables[path] + b" "})
            with self.assertRaisesRegex(ValueError, "Unexpected BUILD-16"):
                review.build16_definitions(tables["changes/definitions.jsonl"], review.FIXES)
            restored = review._boundaries_inverse(tables)
            self.assertEqual(frozen.digest(restored.items()), review.FIXES_TABLES)
            for path, line, field, marker in (
                ("contracts/web.jsonl", 64, "behavior", "401"),
                ("features/F15.jsonl", 68, "accept", "503"),
                ("interactions/W10.jsonl", 161, "result", "awaiting_confirmation"),
            ):
                latest, earlier = (
                    json.loads(data[path].splitlines()[line - 1]) for data in (tables, restored)
                )
                self.assertIn(marker, latest[field])
                self.assertNotIn(marker, earlier[field])
            path = "acceptance/interaction.jsonl"
            latest, earlier = (
                next(r for r in map(json.loads, data[path].splitlines()) if r["id"] == "W10-161")
                for data in (tables, restored)
            )
            self.assertEqual(latest["previous"], earlier)
            self.assertEqual((latest["verdict"], earlier["verdict"]), ("部分验证", "已验证通过"))
            tables, current = restored, review.FIXES
        if current == review.FIXES:
            path = "contracts/web.jsonl"
            with self.assertRaisesRegex(ValueError, "Different 017 fix"):
                review._fixes_inverse(tables | {path: tables[path] + b" "})
            restored = review._fixes_inverse(tables)
            self.assertEqual(frozen.digest(restored.items()), review.RULES_TABLES)
            latest, earlier = (json.loads(data[path].splitlines()[78]) for data in (tables, restored))
            self.assertEqual(latest["id"], "H079")
            self.assertNotEqual(latest["behavior"], earlier["behavior"])
            self.assertEqual(latest | {"behavior": earlier["behavior"]}, earlier)
            tables, current = restored, review.RULES
        if current == review.RULES:
            with self.assertRaisesRegex(ValueError, "Different 017"):
                review._rules_inverse(tables | {"baseline.json": b"{}"})
            tables = review._rules_inverse(tables)
            self.assertEqual(frozen.digest(tables.items()), review.DEVTOOL_TABLES)
            current = review.DEVTOOL
        if current == review.DEVTOOL:
            previous = review._matrix_inverse(tables, review.DEVTOOL)
            self.assertEqual(frozen.digest(previous.items()), review.MATRIX_TABLES)
            path = "features/F24.jsonl"
            latest = json.loads(tables[path].splitlines()[93])
            earlier = json.loads(previous[path].splitlines()[93])
            self.assertEqual(latest["revision"], review.DEVTOOL_PRODUCT)
            self.assertEqual(earlier["revision"], review.MATRIX_PRODUCT)
            self.assertIn("0.35.14", latest["failure"])
            self.assertNotIn("0.35.14", earlier["failure"])
            for altered in (tables | {path: previous[path]}, previous):
                with self.assertRaisesRegex(ValueError, "matrix tables"):
                    review._matrix_inverse(altered, review.DEVTOOL)
            with self.assertRaisesRegex(ValueError, "matrix tables"):
                review._matrix_inverse(tables, review.MATRIX)
            with self.assertRaisesRegex(ValueError, "Unexpected BUILD-16"):
                review.build16_definitions(tables["changes/definitions.jsonl"], review.MATRIX)
            tables = previous
        if current in (review.MATRIX, review.DEVTOOL):
            previous = review._matrix_inverse(tables)
            self.assertEqual(frozen.digest(previous.items()), review.BUILD16_TABLES)
            path = "features/F24.jsonl"
            row = json.loads(previous[path].splitlines()[93])
            self.assertEqual(row["id"], "F24-094")
            self.assertIn("tests/build/prepare_matrix.py:235", row["checks"])
            self.assertNotIn("tests/build/prepare_matrix.py:257", row["checks"])
            with self.assertRaisesRegex(ValueError, "matrix tables"):
                review._matrix_inverse(tables | {path: previous[path]})
            with self.assertRaisesRegex(ValueError, "BUILD-16 tables"):
                review._build16_inverse(previous | {path: tables[path]})
            with self.assertRaisesRegex(ValueError, "Unexpected BUILD-16"):
                review.build16_definitions(tables["changes/definitions.jsonl"], review.BUILD16)
            with self.assertRaisesRegex(ValueError, "Unexpected BUILD-16"):
                review.build16_definitions(previous["changes/definitions.jsonl"], review.MATRIX)

    def test_all_reviewed_inventory_digests_and_untracked_changes(self):
        self.assertEqual(set(review.INVENTORIES.values()), set(review.BASELINES.values()))
        for signature, commit in review.INVENTORIES.items():
            with (
                self.subTest(commit=commit),
                patch.object(frozen, "inventory_digest", return_value=signature),
            ):
                self.assertEqual(review.inventory_commit(BOOK), commit)
        original = Path.read_bytes

        def modified(path):
            return original(path) + (b" " if path == BOOK / "sources/relocations.jsonl" else b"")

        with (
            patch.object(Path, "read_bytes", modified),
            self.assertRaisesRegex(ValueError, "inventory changes"),
        ):
            review.inventory_commit(BOOK)

    def test_changed_tables_and_incomplete_exports_fail_closed(self):
        with TemporaryDirectory() as folder:
            book = Path(folder)
            (book / "baseline.json").write_text("{}\n")
            with self.assertRaisesRegex(ValueError, "inventory changes"):
                review.inventory_commit(book)
        tables = review.previous_tables(BOOK) | {"baseline.json": b"{}\n"}
        with self.assertRaisesRegex(ValueError, "BUILD-16 tables"):
            review._build16_inverse(tables)

    def test_four_builds_keeps_earlier_matrix_locations_historical(self):
        ref = "tests/build/test_matrix.py:277"
        with patch("fe13_mapping_inventory.excerpt", return_value=["test"]) as source:
            args = (review.FOUR_BUILDS, "F24-094", review.FOUR_BUILDS_PRODUCT, ref)
            self.assertTrue(historical_reference(*args))
            source.assert_any_call(review.DEVTOOL_PRODUCT, ref)
            source.assert_called_with(review.FOUR_BUILDS, "tests/build/test_matrix.py:323")
            source.side_effect = [["test"], ["other"]]
            with self.assertRaisesRegex(ValueError, "matrix fixture relocation"):
                historical_reference(*args)

    def test_patch_update_checks_both_moved_workflow_tests(self):
        for old, new in ((134, 138), (260, 264)):
            ref = f"tests/build/test_workflows.py:{old}"
            with (
                self.subTest(ref=ref),
                patch("fe13_mapping_inventory.excerpt", return_value=["test"]) as source,
            ):
                args = (review.PATCH_UPDATE, "F24-103", review.DEPENDENCIES_PRODUCT, ref)
                self.assertTrue(historical_reference(*args))
                source.assert_any_call(review.DEPENDENCIES_PRODUCT, ref)
                source.assert_called_with(review.PATCH_UPDATE, f"tests/build/test_workflows.py:{new}")
                source.side_effect = [["test"], ["different"]]
                with self.assertRaisesRegex(ValueError, "workflow test relocation"):
                    historical_reference(*args)

    def test_browser_command_relocation_requires_the_same_final_line(self):
        ref = "scripts/build/web-tests.sh:50"
        with (
            patch("fe13_mapping_inventory.excerpt", return_value=["browser"]) as source,
            patch("fe13_mapping_inventory.contents") as runner,
        ):
            runner.return_value = [""] * 48 + ["browser"]
            self.assertTrue(historical_reference(review.PROMPTS, "F24-103", "prior", ref))
            source.assert_called_once_with("prior", ref)
            self.assertFalse(historical_reference(review.TOUCH, "F24-103", "prior", ref))
            for bad in ([""] * 49, [""] * 49 + ["browser"]):
                runner.return_value = bad
                with self.assertRaisesRegex(ValueError, "runner relocation"):
                    historical_reference(review.PROMPTS, "F24-103", "prior", ref)


class CandidateSelection(unittest.TestCase):
    def setUp(self):
        self.commit = "e" * 40
        self.projections = {}
        for digest, origin in review.BASELINES.items():
            self.projections[origin] = {
                "docs/product-inventory": "040000 tree " + digest,
                "frontend": "040000 tree " + origin,
                "backend": "040000 tree " + "b" * 40,
                "docs/api-v2.json": "100644 blob " + "a" * 40,
                "docs/events-v2.json": "100644 blob " + "c" * 40,
            }
        self.enterContext(patch.object(review, "_trees", side_effect=self.projections.__getitem__))

    def test_both_variants_are_bound_to_the_reviewed_checkout_not_head(self):
        for origin in review.BASELINES.values():
            self.projections[self.commit] = self.projections[origin].copy()
            with patch("fe13_lab.revision", return_value=self.commit):
                a = inputs(self.commit, "origin")
                b = inputs(self.commit, "rust")
            self.assertEqual((a["backend"], a["frontend"]), (origin, origin))
            self.assertEqual((b["backend"], b["frontend"]), (origin, self.commit))
            self.assertEqual(a["matrix"], "013b64c14359afa1ff67cc3f2345e66a95a7ade4")

    def test_control_recovery_and_prior_web_cannot_exchange_inventory_evidence(self):
        for origin, other in (
            (review.FOUR_BUILDS, review.CONTROL_RECOVERY),
            (review.CONTROL_RECOVERY, review.FOUR_BUILDS),
        ):
            self.projections[self.commit] = self.projections[origin] | {
                "docs/product-inventory": self.projections[other]["docs/product-inventory"]
            }
            with self.subTest(origin=origin), self.assertRaisesRegex(ValueError, "Review main source"):
                review.checkout_inventory(self.commit)

    def test_mixed_frontend_and_inventory_or_changed_contracts_are_not_a_baseline(self):
        for origin in review.BASELINES.values():
            for path in review.MAIN_INPUTS:
                bad = self.projections[origin].copy()
                bad[path] = "changed"
                self.projections[self.commit] = bad
                with (
                    self.subTest(origin=origin, path=path),
                    self.assertRaisesRegex(ValueError, "Review main source"),
                ):
                    review.checkout_inventory(self.commit)
            other = review.ORIGIN if origin != review.ORIGIN else review.MATRIX
            self.projections[self.commit] = self.projections[origin] | {
                "frontend": self.projections[other]["frontend"]
            }
            with self.subTest(origin=origin), self.assertRaisesRegex(ValueError, "Review main source"):
                review.checkout_inventory(self.commit)
        self.projections[self.commit] = bad | {"docs/product-inventory": "unknown"}
        with self.assertRaises(ValueError):
            review.checkout_inventory(self.commit)


if __name__ == "__main__":
    unittest.main()
