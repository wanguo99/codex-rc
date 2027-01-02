"""Offline evidence tests for the 007 no-W index and legacy disposition."""

from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from batch import ROOT
from nonweb_review import (
    attempt_summary,
    blanks,
    direct_tests,
    engineering,
    legacy,
    package,
    report,
    rust,
    tsv,
    verify_cargo,
)
from nonweb_review_notes import LEGACY, REVIEW
from protocol_review_inputs import SOURCE, Inputs
from verify_matrix import checked


class NonwebReviewTests(unittest.TestCase):
    def test_rebuild_current_receipts_not_developer_status(self):
        with TemporaryDirectory() as directory:
            dest = Path(directory) / "report"
            with redirect_stdout(io.StringIO()):
                summary = report(dest, pending=True)
            counts = summary["counts"]
            self.assertEqual((counts["noWeb"], counts["gaps"], counts["references"]), (500, 67, 433))
            self.assertEqual((counts["links"], counts["linked"], counts["shortLinked"]), (429, 204, 175))
            entries = {r["F"]: r for r in tsv(dest / "features.tsv")}
            self.assertEqual(len(entries), 500)
            pending = [r for r in entries.values() if r["历史97项原队列号"] != "—"]
            self.assertEqual(len(pending), 97)
            self.assertEqual(Counter(r["Rust台账状态"] for r in pending), {"已实现": 92, "部分实现": 5})
            self.assertEqual(counts["historicalQueue"]["alsoInReview"], 18)
            self.assertEqual(entries["F01-010"]["参考工程跳过U"], "U0995")
            self.assertIn("empty_name", entries["F19-007"]["主线补测失败"])
            gaps = {r["F"]: r for r in tsv(dest / "review.tsv")}
            self.assertEqual(len(gaps), 67)
            self.assertEqual(gaps["F21-092"]["Cargo定位"], "rust/src/events/feed.rs:500")
            self.assertEqual(gaps["F24-079"]["复核分类"], "仅静态")
            self.assertEqual(gaps["F24-130"]["复核分类"], "仅静态")
            self.assertEqual(gaps["F24-131"]["复核分类"], "部分验证")
            self.assertEqual(
                {f for f, r in gaps.items() if r["复核分类"] == "未通过"}, {"F19-007", "F24-103"}
            )
            self.assertEqual({f for f, r in entries.items() if r["人工复核"] != "—"}, set(gaps))
            excluded = {r["F"]: r for r in tsv(dest / "legacy.tsv")}
            self.assertEqual(len(excluded), 18)
            self.assertEqual(set(excluded) - set(entries), {"F02-016"})
            self.assertEqual(excluded["F02-016"]["生效W"], "W03-174")
            self.assertEqual(excluded["F05-062"]["本次判定"], "仍适用")
            self.assertEqual(len(tsv(dest / "service.tsv")), 234)
            self.assertNotIn("docs/comparison/001/nonweb/review.tsv", summary["inputs"])
            for path in dest.iterdir():
                self.assertNotIn(str(ROOT), path.read_text())
            for name, data in summary["tables"].items():
                self.assertEqual(sha256((dest / name).read_bytes()).hexdigest(), data["sha256"])

    def test_cargo_needs_both_runs_exact_names_and_ignored_methods(self):
        inputs = Inputs(pending=True)
        runs = engineering(inputs)
        names = rust(inputs, runs)
        self.assertEqual(
            Counter(status for _, status in names.values()), {"通过": 499, "默认跳过": 4, "未编入 Linux": 5}
        )
        expected = {runs[g]["run"]: runs[g]["log"] for g in "CD"}
        cargo = inputs.read("native")["cargo"]
        for change in (
            lambda data: data.pop(),
            lambda data: data[0].update(log=data[1]["log"]),
            lambda data: data[0].update(run=data[1]["run"]),
            lambda data: data[0].update(ignored=[]),
            lambda data: data[1].update(passed=496),
            lambda data: data[0].update(passedNamesSha256="0" * 64),
        ):
            broken = deepcopy(cargo)
            change(broken)
            with self.assertRaises(ValueError):
                verify_cargo(names, broken, expected)

    def test_direct_failures_cannot_be_reassigned_or_erased(self):
        inputs = Inputs(pending=True)
        gaps = {line.split("|")[0] for line in REVIEW.splitlines()}
        source = inputs.read("direct")
        label = "DirectReads.test_F19_007_empty_name"
        for change in (dict(status="ok"), dict(feature="F01-010")):
            broken = deepcopy(source)
            broken["cases"][label].update(change)
            with patch.object(inputs, "read", return_value=broken), self.assertRaises(ValueError):
                direct_tests(inputs, gaps)

    def test_explicit_script_links_are_never_recovered_by_similar_names(self):
        records = [{"mode": "initial", "exit": 1}, {"mode": "adapted", "exit": 0, "samples": 0}]
        inputs = SimpleNamespace(
            approved={"package_info"}, services={"C": {"attempts": {"package_info": records}}}
        )
        self.assertEqual(attempt_summary(inputs, "package_info", "D"), ["待回执", ""])
        self.assertEqual(attempt_summary(inputs, "package_information", "C"), ["范围外", ""])
        self.assertEqual(attempt_summary(inputs, "package_info", "C"), [["initial=1", "adapted=0"], 0])

    def test_missing_legacy_id_rejected_even_if_all_were_marked_exempt(self):
        inputs = Inputs(pending=True)
        records = {
            record.split("|")[0]: {"implementation": {"status": "不适用", "commit": "0" * 40}, "updates": []}
            for record in LEGACY.splitlines()
        }
        features = {key: {"名称": "fixture", "生效W": "—"} for key in records}
        features["F02-016"]["生效W"] = "W03-174"
        with patch("nonweb_review.evidence", return_value=[]):
            self.assertEqual(len(legacy(inputs, features, records)), 18)
            records["F02-016"]["implementation"]["status"] = "已实现"
            with self.assertRaises(ValueError):
                legacy(inputs, features, records)

    def test_missing_full_browser_or_package_evidence_is_draft_only(self):
        inputs = SimpleNamespace(pending=True, missing=[])
        with patch.object(Path, "is_file", return_value=False):
            self.assertFalse(package(inputs))
            self.assertEqual(blanks(inputs), [])
            self.assertEqual(inputs.missing, ["original-review.json", "blank.jsonl"])
            inputs.pending = False
            for action in (package, blanks):
                with self.assertRaises(ValueError):
                    action(inputs)

    def test_no_partial_or_mixed_batch_blank_pages(self):
        matrix = checked(SOURCE / "matrix.json")
        for batch in ("wrong", matrix["batch"]):
            row = dict(
                group="A",
                case="blank-immediate",
                engine="chromium",
                view="desktop",
                assets=True,
                passed=True,
                exit=0,
                checks=["fake"],
                browser="test",
                batch=batch,
                run=matrix["groups"]["A"]["run"],
            )
            obj = SimpleNamespace(matrix=matrix, lines=lambda _: [row])
            with patch.object(Path, "is_file", return_value=True), self.assertRaises(ValueError):
                blanks(obj)


if __name__ == "__main__":
    unittest.main()
