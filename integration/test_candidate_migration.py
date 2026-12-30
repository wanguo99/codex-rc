"""Only read frozen objects or synthesize receipts. No product, browser or network invocation."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import candidate_migration as source
import candidate_migration_lab as lab
from scripts.build.common import digest, read

PUBLIC = source.ROOT / "docs/acceptance/007"


class Freeze(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.historical = source.inspect("007")

    def test_even_known_old_freezes_only_allow_inspection(self):
        old = read(PUBLIC / "freeze.json")
        self.assertEqual(self.historical["freeze"], old)
        self.assertEqual(self.historical["matrix"], digest(PUBLIC / "matrix.json"))
        with patch.dict(source.APPROVED, {"007": source.checksum(self.historical)}):
            with self.assertRaises(ValueError):
                source.authorized("007")
        with self.assertRaises(ValueError):
            source.inspect("../007")
        with patch.dict(source.APPROVED, {}, clear=True), patch.object(source, "inspect") as inspect:
            with self.assertRaises(ValueError):
                source.authorized("999")
            inspect.assert_not_called()

    def test_any_change_reopens_source_review(self):
        ref = self.historical | {"number": "999"}
        with patch.dict(source.APPROVED, {"999": source.checksum(ref)}, clear=True):
            for field, edit in (
                ("freeze", ref["freeze"] | {"snapshot": "changed"}),
                ("pins", ref["pins"] | {source.FE: "another"}),
                ("matrix", "changed"),
                ("drivers", "changed"),
            ):
                with (
                    self.subTest(field=field),
                    patch.object(source, "inspect", return_value=ref | {field: edit}),
                ):
                    with self.assertRaisesRegex(ValueError, "changed after review"):
                        source.authorized("999")

    def test_wrong_run_or_cross_batch_builds_rejected_before_execution(self):
        m = read(PUBLIC / "matrix.json")
        v = read(PUBLIC / "versions.json")
        raw = (v, m["sources"], self.historical["freeze"])
        with (
            patch.object(source, "context", return_value=raw),
            patch.object(source, "checked_group", return_value=(PUBLIC, m["groups"]["B"])),
        ):
            with self.assertRaisesRegex(ValueError, "program or Web"):
                source.verify(PUBLIC, self.historical)
        with patch.object(source, "context", return_value=(v, {}, raw[2])):
            with self.assertRaisesRegex(ValueError, "assembly"):
                source.verify(PUBLIC, self.historical)
        with self.assertRaisesRegex(ValueError, "published"):
            source.verify(PUBLIC, self.historical | {"matrix": "different"})

    def test_bindings_apply_only_in_the_new_namespace_even_with_the_same_backend(self):
        candidate = deepcopy(self.historical)
        candidate.update(number="999", matrix="d" * 64)
        candidate["freeze"].update(batch="1" * 32, versions="e" * 64)
        originals = dict(source.rollback.VERSIONS)
        modules = {key: source.adapter(candidate, key) for key in lab.TASKS}
        self.assertEqual(len(modules), 14)
        self.assertEqual(modules["AC-auto"].VERSIONS, {candidate["pins"][source.BE]: "e" * 64})
        self.assertEqual(modules["personal"].review.__globals__["VERSIONS"], modules["AC-auto"].VERSIONS)
        self.assertEqual(modules["inheritance"].candidate_id, "1" * 32)
        self.assertEqual(modules["integrity"].MATRIX, "d" * 64)
        self.assertEqual(modules["settings"].lab.MATRIX, "d" * 64)
        self.assertEqual(modules["authority"].candidate_prepare.__globals__["MATRICES"], {"999": "d" * 64})
        self.assertEqual(modules["extra"].offline_checks.MATRICES, {"999": "d" * 64})
        self.assertEqual(modules["triggers"].INPUTS["999"][1], "1" * 32)
        self.assertEqual(modules["triggers"].FREEZE_007, candidate["freeze"])
        self.assertEqual(source.rollback.VERSIONS, originals)
        self.assertNotIn("999", source.offline_checks.MATRICES)
        self.assertNotIn("999", source.triggers.INPUTS)
        source.check_drivers()

    def test_unchanged_fixture_and_single_binding_sites_required(self):
        with patch.object(source, "REVIEWED", "0" * 64), self.assertRaisesRegex(ValueError, "tools"):
            source._copy("rollback_lab")
        with self.assertRaisesRegex(ValueError, "binding site"):
            source._copy("rollback_lab", [("other binding", "test")])


class Receipts(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name).resolve()
        self.out = self.work / "attempt"
        self.out.mkdir()
        self.batch = read(PUBLIC / "freeze.json")["batch"]
        self.stamp = dict(freeze=dict(batch=self.batch))

    def test_service_receipts_preserve_failed_triggers_without_reclassifying_other_cases(self):
        for task, report, size in (
            ("settings", "preference-retention", 4),
            ("integrity", "batch-integrity", 4),
            ("personal", "personal", 14),
            ("offline", "migration-offline", 6),
            ("extra", "migration/extra", 12),
            ("authority", "reconcile-state", 2),
            ("triggers", "restore-triggers", 6),
            ("inheritance", "inheritance/report", 2),
        ):
            data = read(PUBLIC / (report + ".json"))
            if task == "authority":
                data = data["report"]
            file = "results.json" if task in ("settings", "integrity") else "report.json"
            (self.out / file).write_text(json.dumps(data))
            row = lab.record(self.stamp, self.work, task, int(task == "triggers"))
            with self.subTest(task=task):
                self.assertTrue(row["complete"])
                self.assertEqual(len(row["outcome"]["passed"]) + len(row["outcome"]["failed"]), size)
                self.assertEqual(
                    row["outcome"]["failed"], ["C-imported", "D-imported"] if task == "triggers" else []
                )

    def test_full_browser_grid_and_absent_reports(self):
        self.assertEqual(sum(len(lab.selection(task)) for task in lab.PAIRS), 48)
        self.assertEqual(lab.selection("BD-manual", "D-webkit-desktop"), [("D", "webkit", "desktop")])
        with self.assertRaises(ValueError):
            lab.selection("AC-restart", "A-webkit-touch")
        missing = lab.record(self.stamp, self.work, "AC-auto", 1)
        self.assertFalse(missing["complete"])
        self.assertEqual(len(missing["outcome"]["missing"]), 12)
        self.assertEqual(missing["outcome"]["failed"], [])

    def test_mixed_batch_duplicate_bool_counts_and_incomplete_are_distinct(self):
        data = read(PUBLIC / "restore-triggers.json")
        path = self.out / "report.json"
        data["results"][0]["incomplete"] = True
        path.write_text(json.dumps(data))
        row = lab.record(self.stamp, self.work, "triggers", 2)
        self.assertFalse(row["complete"])
        self.assertEqual(row["outcome"]["missing"], ["C-python"])
        for edit in (
            {"batch": "other"},
            {"results": data["results"] + [data["results"][0]]},
            {"results": [data["results"][0] | {"passed": 1}]},
        ):
            path.write_text(json.dumps(data | edit))
            with self.assertRaises(ValueError):
                lab.evidence("triggers", self.out, self.batch)

    def test_rechecks_only_use_an_unchanged_first_report_and_one_failing_profile(self):
        task = "AC-auto"
        rows = [
            dict(batch=self.batch, restored=g, engine=e, view=v, passed=(g, e, v) != ("C", "webkit", "touch"))
            for g, e, v in lab.selection(task)
        ]
        path = self.out / "results.jsonl"
        path.write_text("".join(json.dumps(x) + "\n" for x in rows))
        first = lab.record(self.stamp, self.work, task, 1)
        self.assertTrue(first["complete"])
        self.assertEqual(first["outcome"]["failed"], ["C-webkit-touch"])
        self.assertFalse(lab.record(self.stamp, self.work, task, 0)["complete"])
        (self.work / "attempt.json").write_text(json.dumps(first))
        a = SimpleNamespace(recheck=self.work, task=task, focus="C-webkit-touch")
        sha = lab.previous(a, self.stamp)
        self.assertEqual(sha, digest(self.work / "attempt.json"))
        a.focus = "A-webkit-touch"
        with self.assertRaisesRegex(ValueError, "one missing"):
            lab.previous(a, self.stamp)
        a.focus = "C-webkit-touch"
        path.write_text(path.read_text() + "\n")
        with self.assertRaises(ValueError):
            lab.previous(a, self.stamp)
