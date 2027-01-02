"""Offline selection, strict input binding and coverage checks for the 010 lineage."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from batch import BE
import candidate_contract_links as links
import candidate_nonweb as coverage
from candidate_review_inputs import Inputs, frozen
import candidate_units
from coverage_index import build, index, jsonlines, latest
from nonweb_review_notes import LEGACY
from nonweb_review import historical_queue, tsv
from observations import field
import protocol_review_inputs as original


class CoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = Inputs(True)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger"
            build(cls.inputs.pins, path)
            cls.features = tsv(path / "features.tsv")
        cls.backend = index(jsonlines(cls.inputs.pins[BE], "docs/progress/backend.jsonl"), "backend")

    def setUp(self):
        self.inputs.extra_tables.clear()

    def test_new_input_namespace_never_redirects_the_old_one(self):
        self.assertEqual(original.SOURCE.name, "007")
        self.assertEqual(frozen.SOURCE.name, "010")
        self.assertNotEqual(frozen.JOINT, original.JOINT)
        for key in self.inputs.inputs:
            if key.startswith("docs/acceptance/"):
                self.assertIn(key.split("/")[2], ("001", "010"))
        with self.assertRaises(ValueError):
            candidate_units.separate("unknown")
        with self.assertRaises(ValueError):
            self.inputs.publish(coverage.COMPARISON / "draft", {}, {})

    def test_stable_main_definition_without_any_assumed_python_success(self):
        evidence = defaultdict(lambda: defaultdict(list))
        coverage.all_features(self.inputs, self.features, evidence)
        rows = self.inputs.extra_tables["all-features"][1]
        self.assertEqual(len(rows), 1442)
        self.assertEqual(sum(bool(r[-1]) for r in rows), 500)
        self.assertEqual(sum(bool(r[-2]) for r in rows), 18)
        self.assertFalse(any(row[6] for row in rows))
        self.inputs.extra_tables.clear()
        with self.assertRaises(ValueError):
            coverage.all_features(self.inputs, self.features[1:] + self.features[-1:], evidence)

    def test_original_queue_and_exclusions_have_distinct_scope(self):
        entries = {r["F"]: r for r in self.features}
        subset = {f: r for f, r in entries.items() if not field(r["生效W"])}
        self.assertEqual(len(historical_queue(entries, subset)), 97)
        excluded = {f for f, r in self.backend.items() if latest(r)["status"] == "不适用"}
        self.assertEqual(sorted(excluded), [r.split("|")[0] for r in LEGACY.splitlines()])
        self.assertEqual(len(excluded), 18)
        self.assertEqual(excluded - subset.keys(), {"F02-016"})

    def test_four_group_contract_labels_need_exact_owners(self):
        http, ws = links.protocol_review.definitions(self.inputs)
        pending = [
            [dict(r, **dict.fromkeys("ABCD", "无成功样本")) for r in http],
            [dict(r, 序号=str(i), **dict.fromkeys("ABCD", "未测试")) for i, r in enumerate(ws, 1)],
        ]
        with patch.object(links, "protocol_rows", return_value=pending):
            links.links(self.inputs, self.features)
        rows = self.inputs.extra_tables["protocol-links"][1]
        self.assertEqual(len(rows), 1442)
        self.assertEqual(sum(bool(r[-1]) for r in rows), 700)
        self.assertEqual(
            {r[0] for r in rows if r[15] != "—" and not r[-1]}, {"F01-031", "F01-032", "F01-033", "F24-022"}
        )
        for idx, key, value in (
            (0, "A", "通过"),
            (1, "C", "待核对"),
            (1, "序号", "62"),
            (0, "主责F", "F24-100"),
        ):
            row = pending[idx][0]
            with patch.dict(row, {key: value}), self.assertRaises(ValueError):
                links.owners((http, ws), pending)

    def test_protocol_links_need_full_summary_including_supplemental_tables(self):
        inputs = Inputs()
        links.links(inputs, self.features)
        indexed = inputs.extra_tables["protocol-links"][1]
        for group, pos in zip("ABCD", range(16, 20), strict=True):
            affected = {row[0] for row in indexed if any("=未通过" in m for m in row[pos])}
            self.assertEqual(len(affected), 19 if group in "AB" else 51)
            self.assertNotIn("F20-041", affected)
        path = links.COMPARISON / "protocols" / "summary.json"
        for change in ("missing", "count", "checksum", "group"):
            fake = links.checked(path)
            if change == "missing":
                del fake["tables"]["channel-cases.tsv"]
            elif change == "count":
                fake["tables"]["rank-confirm.tsv"]["rows"] -= 1
            elif change == "checksum":
                fake["tables"]["upload-partial.tsv"]["sha256"] = "0" * 64
            else:
                fake["groups"]["D"] = fake["groups"]["C"]
            with self.subTest(change=change), patch.object(links, "checked", return_value=fake):
                with self.assertRaises(ValueError):
                    links.protocol_rows(inputs)

    def test_b_python_must_remain_independent_of_first_failure(self):
        r = candidate_units.checked(candidate_units.BOOK / "engineering-B.json")
        separate = candidate_units.resumed_backend(r)
        a = candidate_units.checked(candidate_units.BOOK / "engineering-A.json")
        self.assertEqual(separate["python"], a["suites"]["backend"]["python"])
        second = candidate_units.checked(candidate_units.BOOK / "engineering-B-repeat.json")
        repeated = candidate_units.repeated_b(second, r, self.inputs.matrix)
        self.assertEqual((repeated["frontend"], repeated["backend"]), ("failed", "not-run"))
        self.assertNotEqual(repeated["run"], separate["run"])
        with patch.dict(second["suites"]["frontend"], {"status": "verified"}), self.assertRaises(ValueError):
            candidate_units.repeated_b(second, r, self.inputs.matrix)
        for row, key, value in (
            (r["suites"]["backend"], "status", "verified"),
            (separate, "run", r["run"]),
            (separate, "dirty", False),
            (r["suites"]["frontend"], "status", "verified"),
        ):
            with patch.dict(row, {key: value}), self.assertRaises(ValueError):
                candidate_units.resumed_backend(r)

    def test_original_package_counts_are_not_accepted_implicitly(self):
        prior = coverage.current_notes(None)
        matched = next(r for r in prior.splitlines() if r.startswith("F24-099|"))
        self.assertIn("|待核对|", matched)
        self.assertNotIn("既有包复核", prior)
        fake = coverage.current_notes({"retained": 999, "verifiedPublicFiles": 777})
        row = next(r for r in fake.splitlines() if r.startswith("F24-099|"))
        self.assertIn("999", row)
        self.assertIn("777", row)
        self.assertNotIn("351", row)
        self.assertIn("B/D 资源 281 个", prior)
        self.assertIn("FE13 第 319 项失败", prior)
        self.assertIn("第三轮五套通过", prior)
        self.assertIn("engineering-B-third", prior)
        self.assertNotIn("A/B 五套验证完成", prior)

    def test_third_run_cannot_be_a_relabelled_backend_resume(self):
        def load(name):
            return candidate_units.checked(candidate_units.BOOK / ("engineering-B" + name + ".json"))

        a, b, c = load(""), load("-repeat"), load("-third")

        def runs():
            return coverage.b_records(a, b, c, self.inputs.matrix)

        rows = runs()
        self.assertEqual([row[6] for row in rows], ["failed", "failed", "verified", ""])
        self.assertEqual([row[12] for row in rows], ["not-run", "not-run", "verified", "verified"])
        self.assertEqual([row[15] for row in rows], ["否", "否", "否", "是"])
        self.assertEqual([row[9] for row in rows], [374, 375, 375, ""])
        self.assertEqual(rows[0][10], ["319"])
        self.assertEqual(rows[2][13:15], [1011, 10])
        for obj, key, wrong in (
            (c, "run", b["run"]),
            (c, "batch", a["separateBackend"]["batch"]),
            (c, "frontendSha256", "bad"),
            (c["suites"]["backend"], "status", "not-run"),
            (c["suites"]["frontend"], "notRun", ["browser"]),
            (c["suites"]["backend"]["python"], "modules", []),
        ):
            with self.subTest(field=key), patch.dict(obj, {key: wrong}), self.assertRaises(ValueError):
                runs()

    def test_independent_package_changed_metadata_only(self):
        base = candidate_units.checked(candidate_units.BOOK.parent / "001/original-package.json")
        current = candidate_units.checked(candidate_units.BOOK / "original-package.json")
        coverage.package_archives(self.inputs, base, current)
        for k in ("run", "archiveSha256", "binarySha256"):
            with patch.dict(current, {k: "changed"}), self.assertRaises(ValueError):
                coverage.package_archives(self.inputs, base, current)

    def test_actual_blank_failures_preserve_all_retries(self):
        coverage.blank_repeat(self.inputs)
        first = coverage.first_blank(self.inputs)
        repeated = self.inputs.extra_tables["blank-repeat"][1]
        self.assertEqual(Counter(row["passed"] for row in first), {True: 68, False: 4})
        self.assertEqual(Counter(r[4] for r in repeated), {"断言": 4, "通过": 4})
        self.assertEqual(
            {tuple(r[:4]) for r in repeated if r[4] == "断言"},
            {(r["group"], r["case"], r["engine"], r["view"]) for r in first if not r["passed"]},
        )

    def test_slow_read_split_matches_only_d(self):
        runs = coverage.engineering(self.inputs)
        tests = candidate_units.separate("nonweb_review").rust(self.inputs, runs)
        coverage.rust_runs(self.inputs, runs, tests)
        c, d = self.inputs.extra_tables["rust-runs"][1]
        self.assertEqual(c[-2], [])
        self.assertEqual(d[-2], [coverage.INTERLEAVED])
        self.assertEqual(d[-1], ["rust/src/preferences/prompts.rs:128"])
        self.assertEqual(c[5], d[5])
        with self.assertRaises(ValueError):
            coverage.rust_runs(self.inputs, {"C": runs["D"], "D": runs["C"]}, tests)

    def test_reject_repeated_builds_even_for_identical_programs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = self.inputs.matrix
            for g in ("A", "B", "C", "D", "B-repeat"):
                name = f"engineering-{g}.json"
                (root / name).write_bytes((candidate_units.BOOK / name).read_bytes())
            runs, hashes = candidate_units.values(root, data)
            self.assertEqual((len(runs), len(hashes)), (4, 4))
            receipt = root / "engineering-D.json"
            item = candidate_units.checked(receipt)
            item["run"] = runs["B"]["separateBackend"]["run"]
            receipt.write_text(json.dumps(item))
            with self.assertRaises(ValueError):
                candidate_units.values(root, data)


if __name__ == "__main__":
    unittest.main()
