"""Offline checks for the published FE13 index and synthetic ledger mutations."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe11_baseline import index
from fe11_features import records
from fe13_inventory import previous_tables
from matrix import BOOK
from fe13_mapping import EXPORT, RUST, RUST_SNAPSHOTS, relations, statistics
from fe13_mapping_candidate import compare_spans, locate
from fe13_mapping_history import History, browser, service
from fe13_mapping_results import attempt_index, result_summary, results_by_id, validate
from fe13_mapping_review import GAPS, SCOPE
from fe13_progress import project


class PublishedMapping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = index(map(json.loads, EXPORT.read_bytes().splitlines()))
        cls.active = [r for r in cls.rows.values() if "stage" in r]
        cls.features = index(records("features/F*.jsonl"))
        cls.interactions = index(records("interactions/W*.jsonl"))
        cls.links = index(records("mappings/interaction-feature.jsonl"))
        cls.independent = index(records("mappings/independent.jsonl"))
        cls.old = index(
            map(json.loads, EXPORT.with_name("frontend-fe12-features.jsonl").read_bytes().splitlines())
        )

    def test_all_relationships_and_successors(self):
        active, previous = relations(self.features, self.interactions, self.links, self.old, self.independent)
        self.assertEqual(self.rows.keys(), self.features.keys() | self.interactions.keys())
        self.assertEqual(active, {r["id"] for r in self.active})
        self.assertEqual(sum(len(r["features"]) for r in self.active), 8388)
        for key, old in self.old.items():
            row = self.rows[key]
            self.assertEqual(row["activeW"], old["activeW"])
            self.assertEqual(row.get("retiredW", {}), old["retiredW"])
        for key, ref in self.links.items():
            row = self.rows[key]
            self.assertEqual(row["features"], ref["features"])
            self.assertEqual(row.get("predecessors", []), previous.get(key, []))
            if key not in active:
                self.assertEqual(row["successors"], self.interactions[key]["successors"])
                self.assertNotIn("history", row)
        self.assertEqual(self.rows["W19-346"]["successors"], ["W19-772", "W19-773", "W19-774"])
        self.assertEqual(self.rows["W19-521"]["successors"], ["W19-517", "W19-785"])

    def test_reject_duplicate_or_lost_secondary_owner_and_successor_loop(self):
        for bad in (["F21-030"], ["F21-030", "F09-065", "F09-065"]):
            links = self.links | {"W09-113": {"features": bad}}
            with self.assertRaises(ValueError):
                relations(self.features, self.interactions, links, self.old, self.independent)
        broken = self.interactions | {"W19-346": {"life": "已替换", "successors": ["W19-346"]}}
        with self.assertRaises(ValueError):
            relations(self.features, broken, self.links, self.old, self.independent)
        with self.assertRaises(ValueError):
            relations(
                self.features, self.interactions, self.links, self.old, self.independent | {"F02-016": {}}
            )

    def test_each_web_side_and_independent_responsibility(self):
        for key, row in self.rows.items():
            self.assertNotIn("status", row)
            if key in self.independent:
                self.assertTrue(row["independent"]["owners"] and row["independent"]["accept"], key)
                self.assertTrue(row.get("originService") or row.get("origin"), key)
            if "stage" in row or (key in self.features and self.features[key]["frontend"]):
                self.assertTrue(row["origin"] and all(s.startswith("frontend/") for s in row["origin"]), key)
                sites = row.get("rustReviewed", []) + row.get("rustCandidates", [])
                self.assertTrue(sites and all(s.startswith("rust-frontend/") for s in sites), key)
        self.assertEqual(self.rows["F24-017"]["independent"]["owners"], ["后端", "前端"])
        self.assertIn("不执行长稳", self.rows["F24-110"]["independent"]["boundary"])
        self.assertTrue(self.rows["F24-102"]["independent"]["missingCheck"])
        self.assertEqual(self.rows["F18-013"]["originChecks"]["U0535"]["body"], "superseded")
        self.assertEqual(self.rows["F18-016"]["originChecks"]["U0529"]["body"], "superseded")

    def test_stage_exceptions_and_historical_denominators(self):
        History.verify(self.active)
        totals = statistics(self.rows, RUST)
        self.assertEqual(totals["historical"], {"已验证通过": 4444, "部分验证": 2699, "存在功能差距": 9})
        self.assertEqual(RUST_SNAPSHOTS["881b641535ea74a2ae56984523a57f6215a8bd6a"], (99, 14, 90))
        self.assertEqual(
            tuple(totals[k] for k in ("pendingFeatures", "pendingWithW", "pendingW")),
            RUST_SNAPSHOTS[RUST],
        )
        self.assertEqual(totals["rustQueue"], {"已实现": 881, "部分实现": 9, "未实现": 48, "占位实现": 4})
        self.assertEqual(self.rows["W09-113"]["stage"], "FE13.11")
        self.assertEqual(self.rows["W24-098"]["stage"], "FE13.8")
        for n in range(129, 135):
            self.assertEqual(self.rows[f"W22-{n}"]["stage"], "FE13.10")
        with self.assertRaises(ValueError):
            History.verify(self.active[:-1])

    def test_preserve_review_and_service_gaps_without_promotion(self):
        self.assertEqual(
            {k for k, v in self.rows.items() if "review" in v.get("rustLedger", {})}, SCOPE.keys()
        )
        f = self.rows["F02-016"]
        self.assertEqual(f["rustLedger"]["status"], "不适用")
        self.assertEqual(f["scopeConflict"]["priority"], "P0")
        self.assertEqual(f["originChecks"]["U0962"]["source"], "tests/test_web_accounts.py:1208-1294")
        w = self.rows["W03-174"]
        self.assertEqual(w["followUp"]["review"], f["id"])
        self.assertIn("mock", w["history"])
        self.assertNotIn("paired", w["history"])
        self.assertEqual(self.rows["W09-113"]["inventoryEvidence"]["driver"], ["V1753"])
        self.assertNotIn("mock", self.rows["W19-491"]["history"])
        self.assertIn("conflict", self.rows["W19-491"]["history"]["review"])
        self.assertEqual(self.rows["W19-700"]["history"]["status"], "部分验证")
        self.assertIn("pairedSubset", self.rows["W24-794"]["history"])
        self.assertNotIn("paired", self.rows["W24-794"]["history"])
        for key in GAPS:
            row = self.rows[key]
            self.assertEqual(row["history"]["pairedGap"], "D")
            self.assertTrue(all(row["followUp"][field] for field in ("owner", "priority", "input", "proof")))

    def test_historical_repair_trace_is_not_a_current_result(self):
        repairs = self.rows["W09-122"]["history"]["repairs"]
        self.assertEqual([r["issue"] for r in repairs], ["R51", "R57"])
        self.assertTrue(all(len(r["commit"]) == 40 for r in repairs))
        issue = self.rows["W07-266"]["history"]["repairs"][0]
        self.assertEqual(issue["issue"], "R09")
        self.assertTrue(issue["test"])
        self.assertEqual(issue["report"], "frontend-fe11-repairs.md:71")
        self.assertEqual(self.rows["W19-358"]["history"]["pairedGap"], "D")
        self.assertEqual([r["issue"] for r in self.rows["W19-358"]["history"]["repairs"]], ["R23", "R46"])

    def test_websocket_http_and_trigger_are_distinct(self):
        self.assertEqual(self.rows["W03-174"]["transport"], ["H022"])
        self.assertEqual(self.rows["W03-174"]["requires"], ["H027"])
        self.assertEqual(self.rows["W11-044"]["transport"], ["H060"])
        self.assertEqual(self.rows["W11-044"]["requires"], ["H060"])
        self.assertEqual(self.rows["W06-177"]["transport"], ["E00"])
        self.assertEqual(self.rows["W23-003"]["transport"], ["P02", "T00", "T01"])
        for name, count in (("transport", "calls"), ("requires", "requires"), ("examples", "examples")):
            observed = Counter(x for row in self.active for x in row.get(name, []))
            # Current H086 gained seven direct upload checks. Compare both
            # sequences to their own inputs, including the frozen FE13.4 index.
            old = previous_tables(BOOK)
            historical = Counter(
                op
                for path, data in old.items()
                if path.startswith("interactions/")
                for row in map(json.loads, data.splitlines())
                if row["id"] in self.rows and "stage" in self.rows[row["id"]]
                for op in row[name]
            )
            self.assertEqual(observed, historical)
            current = Counter(
                op
                for row in self.interactions.values()
                if "stage" in self.rows[row["id"]]
                for op in row[name]
            )
            self.assertEqual(
                current, Counter({r["id"]: r[count] for r in records("mappings/operations.jsonl")})
            )


class CandidateLocations(unittest.TestCase):
    @patch("fe13_mapping_candidate.positions")
    @patch("fe13_mapping_candidate.tree")
    def test_changed_interior_is_not_an_alignment(self, tree, positions):
        ref = "rust-frontend/src/test.ts:1-3"
        tree.return_value = {"rust-frontend/src/test.ts": "after", "frontend/src/test.ts": "before"}
        before = ["a", "b", "c"]
        positions.return_value = compare_spans(before, ["header", *before])
        self.assertEqual(locate("candidate", ref), ("aligned", "rust-frontend/src/test.ts:2-4"))
        for after in (["a", "changed", "c"], ["a", "b", "insert", "c"], ["a", "c"]):
            positions.return_value = compare_spans(before, after)
            self.assertEqual(locate("candidate", ref), ("edited", None))
        tree.return_value = {}
        self.assertEqual(locate("candidate", ref), ("removed", None))

    @patch("fe13_mapping_candidate.tree", return_value={})
    @patch("fe13_mapping_candidate.contents")
    def test_reviewed_anchor_must_remain_unique(self, contents, tree):
        ref = "rust-frontend/src/old.ts:1"
        with patch.dict("fe13_mapping_candidate.REPLACEMENTS", {ref: ("rust-frontend/src/new.ts", "token")}):
            contents.return_value = ["foo", "new token"]
            self.assertEqual(locate("candidate", ref), ("reviewed", "rust-frontend/src/new.ts:2"))
            for body in (["foo"], ["token", "token"]):
                contents.return_value = body
                with self.assertRaises(ValueError):
                    locate("candidate", ref)
            tree.return_value = {"rust-frontend/src/old.ts": "before", "frontend/src/old.ts": "before"}
            self.assertEqual(locate("earlier", ref), ("same", ref))

    @patch("fe13_mapping_candidate.tree", return_value={})
    @patch("fe13_mapping_candidate.contents")
    def test_reviewed_span_requires_each_anchor_in_order(self, contents, tree):
        ref = "rust-frontend/src/old.ts:1-3"
        changed = {ref: ("rust-frontend/src/new.ts", "verify()", "clear()", "publish()")}
        with patch.dict("fe13_mapping_candidate.REPLACEMENTS", changed):
            contents.return_value = ["header", "verify()", "other()", "clear()", "publish()"]
            self.assertEqual(locate("candidate", ref), ("reviewed", "rust-frontend/src/new.ts:2-5"))
            for body in (
                ["verify()", "publish()"],
                ["verify()", "clear()", "clear()", "publish()"],
                ["clear()", "verify()", "publish()"],
                ["verify() clear()", "publish()"],
            ):
                contents.return_value = body
                with self.subTest(body=body), self.assertRaises(ValueError):
                    locate("candidate", ref)


class HistoryEvidence(unittest.TestCase):
    def test_related_or_incomplete_is_not_direct(self):
        proof = {
            "web": {
                "chromium": [1],
                "webkit": {"review": ["shared"], "related": [2]},
                "firefox": {"review": ["incomplete"], "related": []},
            }
        }
        self.assertEqual(
            browser(proof), dict(mock=["chromium"], related=["webkit"], review=["incomplete", "shared"])
        )

    def test_require_exact_service_id_and_preserve_caveats(self):
        proof = {"service": {"B": {"direct": [1]}, "C": {"negativeSuffix": [2]}, "D": {"withGap": [3]}}}
        reports = {"services": [{"B": {"direct": ["W01-001"]}}]}
        with self.assertRaises(ValueError):
            service("W01-002", proof, reports)
        row = service("W01-001", proof, reports)
        self.assertEqual(row["paired"], ["B"])
        self.assertEqual(row["pairedLimits"], {"C": ["negativeSuffix"], "D": ["withGap"]})


class AttemptReferences(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.summary = b'{"exit":1}\n'
        (self.root / "summary.json").write_bytes(self.summary)
        self.python = "python-failures.jsonl"
        self.web = "web-records.jsonl"
        self.observed = {"W01-001": {}, "W01-002": {}, "W01-003": {}}

    @patch("fe13_web_records.load")
    @patch("fe13_failures.load")
    def test_record_lines_and_attempt_numbers_are_distinct(self, failures, web):
        (self.root / self.python).write_bytes(b"python")
        (self.root / self.web).write_bytes(b"web")
        one, two, three = self.observed
        failures.return_value = (
            {"jobs": 1},
            [
                dict(
                    group="A",
                    channel="replay",
                    referenceW=[one],
                    attempts=[
                        dict(stageW=[one], discardedW=[two], observedW=[]),
                        dict(observedW=[one, two]),
                    ],
                )
            ],
        )
        web.return_value = (
            {"runs": 2},
            [
                dict(group="A", ineligibleHits={}),
                dict(group="B", ineligibleHits=dict(node=[one], webkit=[one, two])),
            ],
        )
        headers, refs = attempt_index(self.root, self.summary, self.observed)
        failures.assert_called_once_with(b"python", self.summary, self.observed)
        web.assert_called_once_with(b"web", self.summary, self.observed)
        self.assertEqual(headers, {self.python: {"jobs": 1}, self.web: {"runs": 2}})
        job = dict(file=self.python, group="A", channel="replay", line=2)
        run = dict(file=self.web, group="B", field="ineligibleHits", line=3)
        self.assertEqual(
            refs[one],
            [
                dict(job, field="referenceW"),
                dict(job, field="stageW", attempt=1),
                dict(job, field="observedW", attempt=2),
                dict(run, runtime="node"),
                dict(run, runtime="webkit"),
            ],
        )
        self.assertEqual(
            refs[two],
            [
                dict(job, field="discardedW", attempt=1),
                dict(job, field="observedW", attempt=2),
                dict(run, runtime="webkit"),
            ],
        )
        self.assertNotIn(three, refs)
        self.assertEqual(self.observed, {one: {}, two: {}, three: {}})

    def test_changed_summary_or_missing_history_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "summary changed"):
            attempt_index(self.root, self.summary.strip(), self.observed)
        with self.assertRaises(FileNotFoundError):
            attempt_index(self.root, self.summary, self.observed)
        (self.root / self.python).write_bytes(b"python")
        with patch("fe13_failures.load", return_value=({}, [])), self.assertRaises(FileNotFoundError):
            attempt_index(self.root, self.summary, self.observed)


class ObservationLedger(unittest.TestCase):
    def test_progress_can_only_grow_by_the_published_suffix(self):
        base = dict(id="W01-001", life="生效", updates=[{"status": "原记录"}])
        record = dict(evidence={"stage": "FE13.10"})
        additions = {"W01-001": [record]}
        rows, count = project([base], [base], additions)
        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["updates"], [*base["updates"], record])
        self.assertEqual(project([base], rows, additions), (rows, 0))
        for bad in (dict(base, updates=[]), dict(base, life="已替换"), dict(base, id="other")):
            with self.assertRaises(ValueError):
                project([base], [bad], additions)
        for invalid in ({"W01-001": [record, record]}, {"missing": [record]}):
            with self.assertRaises(ValueError):
                project([base], [base], invalid)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        docs = self.root / "docs"
        docs.mkdir()
        self.path = docs / "runs.jsonl"
        (docs / "fixture.txt").write_text("fixture\nW01-001\n")
        self.available = {"W01-001": {}, "W01-002": {"successors": ["W01-001"]}}
        self.row = dict(
            id="W01-001",
            group="A",
            commit="a" * 40,
            backend="b" * 40,
            kind="direct",
            status="部分验证",
            input="synthetic input",
            actual="observed",
            remaining="pending",
            environment=["fixture"],
            evidence=["docs/fixture.txt:2"],
            fixes=[],
        )

    def write(self, *rows):
        self.path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        return results_by_id(self.path, self.available, self.root)

    @patch("fe13_mapping_results.check_commit")
    @patch("fe13_mapping_results.excerpt")
    def test_no_overwriting_previous_failure_or_merging_candidates(self, excerpt, check):
        gap = dict(self.row, status="存在功能差距", owner="fixture", priority="P1")
        repeat = dict(self.row, commit="d" * 40, fixes=["c" * 40])
        mock = dict(self.row, group="origin-mock", kind="trigger")
        del mock["backend"]
        results = self.write(gap, repeat, mock)
        check.assert_any_call("c" * 40)
        excerpt.assert_any_call("d" * 40, "docs/fixture.txt:2")
        self.assertEqual(results["W01-001"], [gap, repeat, mock])
        summary = result_summary(results)
        self.assertEqual(summary["distinctW"], 1)
        self.assertEqual(len(summary["runs"]["A"]), 2)
        self.assertEqual(len(summary["runs"]["origin-mock"]), 1)
        with self.assertRaises(ValueError):
            self.write(gap, gap)

    @patch("fe13_mapping_results.check_commit")
    @patch("fe13_mapping_results.excerpt")
    def test_pin_separate_test_and_report_revisions(self, excerpt, check):
        (self.root / "scripts").mkdir()
        (self.root / "scripts/check.py").write_text("assert True\n")
        refs = ["scripts/check.py:1", "docs/fixture.txt:2"]
        base = dict(self.row, evidence=refs, checkout="c" * 40)
        self.write(base)
        excerpt.assert_any_call("c" * 40, refs[0])
        later = dict(base, testCommit="d" * 40, reportCommit="e" * 40)
        self.write(later)
        for revision, ref in zip(("d" * 40, "e" * 40), refs, strict=True):
            check.assert_any_call(revision)
            excerpt.assert_any_call(revision, ref)
        for key in ("checkout", "testCommit", "reportCommit"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.write(dict(later, **{key: ""}))

    @patch("fe13_mapping_results.check_commit")
    @patch("fe13_mapping_sources.contents")
    def test_current_report_cannot_supply_missing_historical_lines(self, contents, _):
        contents.return_value = ["only one line"]
        with self.assertRaisesRegex(ValueError, "Bad anchor"):
            self.write(dict(self.row, reportCommit="f" * 40))
        contents.assert_called_once_with("f" * 40, "docs/fixture.txt")

    @patch("fe13_mapping_results.check_commit")
    def test_reject_unscoped_observation_missing_or_circular_evidence(self, _):
        for bad in (
            {"id": "W01-002"},
            {"id": "F99-999"},
            {"group": "Z"},
            {"group": "rust-mock"},
            {"backend": ""},
            {"kind": "trigger", "status": "已验证通过"},
            {"kind": "indirect", "status": "已验证通过"},
            {"status": "存在功能差距"},
            {"environment": []},
            {"evidence": []},
            {"fixes": ["a", "a"]},
            {"evidence": ["docs/fixture.txt:1-3"]},
            {"evidence": ["docs/fixture.txt:2-1"]},
            {"evidence": ["docs/runs.jsonl:1"]},
            {"evidence": ["docs/../docs/fixture.txt:1"]},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.write(dict(self.row, **bad))

    def test_no_abbreviated_commits(self):
        with self.assertRaises(ValueError):
            validate(dict(self.row, commit="1234"), self.available, self.path, self.root)
