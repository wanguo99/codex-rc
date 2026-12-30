"""Offline group A checks against the published 001 evidence and synthetic 007 counters."""

from copy import deepcopy
import unittest

import baseline_profiles as lab


class Original(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result, cls.profiles, cls.repeats = lab.report("001", lab.ROOT / "docs/acceptance/001")

    def test_full_baseline_and_control_separation(self):
        summary = self.result
        self.assertEqual(len(summary["sources"]), 51)
        self.assertEqual(summary["sources"].keys(), summary["firstPublished"].keys())
        self.assertEqual(len(self.profiles), 987)
        self.assertEqual(summary["observed"]["controls"], {"通过": 134})
        self.assertEqual(summary["observed"]["businessRows"], 853)
        self.assertEqual(
            summary["observed"]["business"],
            {"通过": 732, "断言": 85, "超时": 24, "夹具或报告": 9, "已复现差距": 3},
        )
        self.assertEqual(
            summary["unique"],
            dict(profiles=818, cases=162, allPassed=711, allFailed=104, mixed=3, repeated=33),
        )
        self.assertEqual(len(self.repeats), 33)
        self.assertEqual(sum(int(row[3]) - 1 for row in self.repeats), 35)
        self.assertTrue(all(row[0] != "clients" for row in self.repeats))
        self.assertTrue(all(len(row) == len(lab.HEADER.split()) for row in self.profiles))
        self.assertTrue(all(len(row) == len(lab.REPEATS.split()) for row in self.repeats))

    def test_only_three_changed_verdicts_and_original_failures_retained(self):
        mixed = {tuple(row[:3]): row for row in self.repeats if row[6] == "是"}
        self.assertEqual(
            set(mixed),
            {
                ("uploads", "webkit", "desktop"),
                ("uploads", "webkit", "touch"),
                ("retention", "webkit", "touch"),
            },
        )
        for row in mixed.values():
            self.assertEqual(row[3:6], ["2", "1", "1"])
            self.assertTrue(row[8][0].endswith("=夹具或报告" if row[0] == "retention" else "=断言"))
            self.assertTrue(row[9][0].endswith("=通过"))
            self.assertFalse(row[10])
        row = mixed["retention", "webkit", "touch"]
        self.assertEqual(row[8], ["retention.jsonl:24=夹具或报告"])
        self.assertEqual(row[9], ["recheck-retention.jsonl:2=通过"])

    def test_no_execution_order_from_commit_or_filename(self):
        tie = next(row for row in self.repeats if row[0] == "competition")
        self.assertFalse(tie[8] or tie[9])
        self.assertEqual(len(tie[10]), 2)
        rank = next(row for row in self.repeats if row[:3] == ["ranks-session", "chromium", "touch"])
        self.assertEqual(rank[6:8], ["否", "是"])
        self.assertTrue(rank[8][0].startswith("ranks.jsonl:"))
        self.assertTrue(rank[9][0].startswith("ranks-explain.jsonl:"))
        self.assertEqual(
            self.result["firstPublished"]["ranks.jsonl"],
            self.result["firstPublished"]["ranks-explain.jsonl"],
        )

    def test_refuse_partial_historical_manifest(self):
        with self.assertRaises(ValueError):
            lab.old_sources({"matrix.json": self.result["matrix"]}, set())


class Joint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix, _ = lab.inputs_for(
            lab.ROOT / "docs/acceptance/007", lab.read_pins(lab.ROOT / "integration/batches/007.json")
        )
        cls.files = {
            name: [
                dict(
                    batch=lab.JOINT,
                    group=group,
                    run=cls.matrix["groups"][group]["run"],
                    case=case,
                    engine=engine,
                    browser=lab.ENGINES[engine],
                    view=view,
                    assets=True,
                    checks=["synthetic"],
                    passed=True,
                    exit=0,
                )
                for group, case, engine, view in sorted(scope)
            ]
            for name, scope in lab.joint_scope().items()
            if any(k[0] == "A" for k in scope)
        }

    def collect(self, files):
        return lab.collect("007", files.items(), self.matrix)

    def test_candidate_requires_both_candidate_matrix_and_receipts(self):
        matrix, _ = lab.inputs_for(
            lab.ROOT / "docs/acceptance/010", lab.read_pins(lab.ROOT / "integration/batches/010.json")
        )
        with self.assertRaises(ValueError):
            lab.collect("010", self.files.items(), self.matrix)
        with self.assertRaises(ValueError):
            lab.collect("010", self.files.items(), matrix)
        files = deepcopy(self.files)
        for source in files.values():
            for row in source:
                row.update(batch=matrix["batch"], run=matrix["groups"][row["group"]]["run"])
        rows, scope = lab.collect("010", files.items(), matrix)
        self.assertEqual(len(rows), 1069)
        self.assertEqual(lab.role("010", "extra.jsonl", "clients", True, scope)[1], "未列入 010 正式输入")

    def test_exact_primary_plus_additional(self):
        self.assertEqual(len(self.files), 38)
        rows, scope = self.collect(self.files)
        self.assertEqual(len(rows), 1069)
        self.assertEqual(lab.totals(rows)["controlRows"], 146)
        self.assertEqual(len(lab.count_profiles(rows)), 923)
        subset = [r for r in self.files["draft-loss.jsonl"] if r["group"] == "A"][:2]
        rows, _ = self.collect({"extra.jsonl": subset, **self.files})
        self.assertEqual(len(rows), 1071)
        self.assertEqual(sum(row[0] not in scope for row in rows), 2)
        self.assertEqual(lab.role("007", "extra.jsonl", "clients", True, scope)[0], "附加")

    def test_missing_suite_cannot_be_repaired_with_a_retry_or_a_only(self):
        files = self.files.copy()
        files["extra.jsonl"] = files.pop("draft-loss.jsonl")
        with self.assertRaises(ValueError):
            self.collect(files)
        files["draft-loss.jsonl"] = [r for r in files["extra.jsonl"] if r["group"] == "A"]
        with self.assertRaises(ValueError):
            self.collect(files)
        files["draft-loss.jsonl"] = files["extra.jsonl"][:-1]
        with self.assertRaises(ValueError):
            self.collect(files)

    def test_refuse_mixed_program_browser_or_result(self):
        for changes in (
            dict(batch=lab.ORIGINAL),
            dict(run="another"),
            dict(browser="200.0"),
            dict(assets=False),
            dict(exit=1),
            dict(checks=[]),
            dict(engine="unknown"),
        ):
            files = self.files.copy()
            items = files["draft-loss.jsonl"] = deepcopy(files["draft-loss.jsonl"])
            items[0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.collect(files)
        with self.assertRaises(ValueError):
            self.collect(self.files | {"repeat.jsonl": [items[1], items[1]]})

    def test_unreported_browser_and_reproduced_gap_cannot_count_as_success(self):
        files = self.files.copy()
        items = files["draft-loss.jsonl"] = deepcopy(files["draft-loss.jsonl"])
        items[0].update(browser=None, passed=False, exit=1, failure="unverified", reason="fixture-or-report")
        items[1].update(passed=False, exit=0, failure="synthetic.gap", reason="gap-reproduced")
        rows, _ = self.collect(files)
        self.assertEqual(lab.totals(rows)["controls"]["夹具或报告"], 1)
        self.assertEqual(lab.totals(rows)["controls"]["已复现差距"], 1)
        items[1]["exit"] = 1
        with self.assertRaises(ValueError):
            self.collect(files)


if __name__ == "__main__":
    unittest.main()
