"""Offline tests for combining FE13 observations. No fake browser or service is granted a pass."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe13_evidence as review

ONE, TWO, THREE = "W01-001", "W01-002", "W01-003"
ENGINES = ("chromium", "firefox", "webkit")


def manifest():
    return {
        group: dict(
            lab=f".local/lab-{group}",
            browser=["fe-tasks-a", ".local/fe-tasks-b"],
            retry=[["fe-tasks-a", "fe-tasks-b"]],
            services=[f"fe11-{group}-a"],
            replay=[f"fe13-replay-{group}-a"],
        )
        for group in ("A", "B")
    }


def batch(group):
    node = "domain session-list auth-coordinator assets".split()
    core = "browser operations accessibility landscape history-window login receipts auth-baseline timeline".split()
    if group == "B":
        node += ["interactions", "runtime"]
        core += "recovery http review conversation tasks task-review usage delta".split()
    runs = {}
    for engine in ENGINES:
        runs[engine] = dict(engine=engine, suite="workspace", args=["--conditions"], filtered=False)
        runs["full-" + engine] = dict(
            engine=engine, suite="history", args=["--cases", "--conditions"], filtered=False
        )
        for suite in core + (node if engine == "chromium" else []):
            runs[suite + "-" + engine] = dict(engine=engine, suite=suite, args=[], filtered=False)
    return runs


def browser(engines):
    return {
        engine: [
            {"id": ONE, "level": "直接" if engine in engines else "未测"},
            {"id": TWO, "level": "触发" if engine == "webkit" else "间接"},
            {"id": THREE, "level": "未测"},
        ]
        for engine in review.CORES
    }


def pair(before="failed", after="observed", field="job"):
    return {
        "record": "pair",
        field: "example",
        "engine": "webkit",
        "A": {"attempts": [[1, 2, before], [2, 1, after]]},
        "B": {"attempts": [[1, 3, "failed"]]},
    }


def anchor(wid, run=2, group="A", kind="assertion", **extra):
    return dict(
        record="check",
        job="example",
        run=run,
        group=group,
        line={1: 2, 2: 1}[run],
        engine="webkit",
        kind=kind,
        w=wid,
        **extra,
    )


class ManifestFolders(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(review, "ROOT", self.root))
        self.data = manifest()
        for request in self.data.values():
            local = self.root / request["lab"] / ".local"
            for channel in ("browser", "services", "replay"):
                for name in request[channel]:
                    (local / Path(name).name).mkdir(parents=True)
            (local / "tmp").mkdir()
            (local / "fe13-history.jsonl").touch()
        self.b = self.root / self.data["B"]["lab"] / ".local"

    def test_complete_sets_include_all_attempts_but_not_other_private_files(self):
        review.validate_manifest(self.data)
        review.check_run_folders(self.data)
        for name, channel in (
            ("fe-history-third-run", "browser"),
            ("fe11-B-third-run", "services"),
            ("fe13-replay-B-third-run", "replay"),
        ):
            with self.subTest(channel=channel):
                (self.b / name).mkdir()
                with self.assertRaisesRegex(ValueError, f"unlisted B {channel}"):
                    review.collect("a" * 40, self.data)
                self.data["B"][channel].append(name)
                review.check_run_folders(self.data)

    def test_missing_or_linked_attempt_and_extra_attempt_from_another_group(self):
        run = self.b / "fe11-B-a"
        run.rmdir()
        with self.assertRaisesRegex(ValueError, "Missing"):
            review.check_run_folders(self.data)
        run.symlink_to(self.b / "tmp", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Linked"):
            review.check_run_folders(self.data)
        run.unlink()
        run.mkdir()
        (self.b / "fe11-A-x").mkdir()
        with self.assertRaisesRegex(ValueError, "unlisted B services"):
            review.check_run_folders(self.data)

    def test_python_only_reaudit_rejects_incomplete_python_scope(self):
        import fe13_failures

        (self.b / "fe-history-diagnostic").mkdir()
        review.check_run_folders(self.data, fe13_failures.CHANNELS)
        (self.b / "fe13-replay-B-extra").mkdir()
        with self.assertRaisesRegex(ValueError, "unlisted B replay"):
            fe13_failures.collect(self.data, b"{}", {})


class EvidenceTests(unittest.TestCase):
    def test_browser_and_python_channels_cannot_mix_runtime_versions(self):
        versions = dict(chromium="111", firefox="125", webkit="20.0")
        nodes = {"A": {"v22.0.0"}, "B": {"v22.0.0"}}
        self.assertEqual(
            review.runtime_versions(nodes, versions, versions.copy()),
            {"webNode": "v22.0.0", "pythonBrowsers": versions},
        )
        for invalid in [set(), {None}, {"v22.1.0"}, {"v22.0.0", "v22.1.0"}]:
            with self.subTest(nodes=invalid), self.assertRaises(ValueError):
                review.runtime_versions(nodes | {"B": invalid}, versions, versions)
        for changes in [{"webkit": ""}, {"webkit": "20.1"}, {"extra": "1"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review.runtime_versions(nodes, versions | changes, versions)
        missing = dict(chromium="111", webkit="20.0")
        with self.assertRaises(ValueError):
            review.runtime_versions(nodes, missing, missing)

    def setUp(self):
        self.rows = review.observed([ONE, TWO, THREE])
        review.browser(self.rows, "A", browser({"chromium", "firefox", "webkit"}))
        review.browser(self.rows, "B", browser({"node"}))
        self.features = {"F01-001": {ONE}, "F01-002": {ONE, TWO}, "F01-003": {THREE}, "F01-004": set()}

    def test_distinguishes_node_three_cores_and_partial_feature(self):
        summary = review.describe(self.rows, self.features)
        self.assertEqual(summary["B"]["webDirect"]["interactions"], 0)
        self.assertEqual(summary["B"]["nodeDirect"]["interactions"], 1)
        self.assertEqual(summary["A"]["webThree"]["features"], dict(all=1, some=1, none=1, withoutW=1))
        self.assertEqual(summary["A"]["noObservation"]["interactions"], 1)
        self.assertEqual(summary["B"]["webThree"]["interactions"], 0)
        self.assertEqual(summary["A"]["nodeDirect"]["interactions"], 0)
        self.assertEqual(next(review.compact(self.rows))["B"]["web"], {"直接": "N", "未测": "CFW"})

    def test_ineligible_hits_stay_distinct_from_eligible_indirect_and_transport(self):
        rows = review.observed([ONE, TWO, THREE])
        events = browser(set())
        for items in events.values():
            items[0].update(level="间接", ineligibleHits={"old": ["failed"]})
            if items[1]["level"] == "间接":
                items[1].update(ineligibleHits={"old": ["failed"]}, hits={"old": ["complete"]})
        events["firefox"][2].update(level="间接", ineligibleHits={"old": ["skipped"]})
        events["webkit"][2].update(level="触发", transportOnly={"H01": ["run"]})
        review.browser(rows, "A", events)
        one, two, three = review.compact(rows)
        self.assertEqual(one["A"]["web"], {"ineligibleOnly": "CFWN"})
        self.assertEqual(two["A"]["web"], {"间接": "CFN", "触发": "W"})
        self.assertEqual(three["A"]["web"], {"ineligibleOnly": "F", "未测": "CN", "触发": "W"})
        summary = review.describe(rows, self.features)["A"]
        self.assertEqual(summary["bestIncludingNode/ineligibleOnly"]["interactions"], 1)
        self.assertEqual(summary["anyObservation"]["interactions"], 2)
        self.assertEqual(summary["noObservation"]["interactions"], 1)

    def test_observation_intersection_keeps_negative_and_derived_labels(self):
        review.service(
            self.rows, [anchor(ONE, flags=["negative-text"]), anchor(THREE, kind="derived"), pair()], "replay"
        )
        summary = review.describe(self.rows, self.features)["A"]
        self.assertEqual(summary["webDirectWithPythonLabel"]["interactions"], 1)
        self.assertEqual(summary["anyObservation"]["interactions"], 3)
        self.assertEqual(summary["replay/qualified"]["interactions"], 1)
        self.assertEqual(summary["replay/derived"]["interactions"], 1)
        self.assertNotIn("replay/assertion", summary)
        self.assertNotIn("both", summary)
        self.assertNotIn("anyAnchor", summary)

    def test_replay_only_uses_latest_and_preserves_controlled_labels(self):
        records = [anchor(ONE, flags=["controlled-text"]), anchor(ONE, flags=["trigger-text"]), pair()]
        review.service(self.rows, records, "replay")
        info = list(review.compact(self.rows))[0]
        self.assertEqual(
            info["A"]["replay"],
            {"controlled-text": "W", "trigger-text": "W", "qualified": "W", "retried": "W"},
        )
        self.assertNotIn("replay", info["B"])
        self.assertEqual(review.describe(self.rows, self.features)["A"]["anyPythonLabel"]["interactions"], 1)

    def test_failure_supersedes_success_and_unnamed_trace_has_no_w(self):
        records = [anchor(ONE, 1), anchor(None), pair("observed", "failed")]
        review.service(self.rows, records, "replay")
        self.assertNotIn("replay", self.rows[ONE]["A"])

    def test_counterexample_is_not_classed_as_a_positive_confirmation(self):
        item = dict(
            record="W",
            case="example",
            run=2,
            group="A",
            line=1,
            engine="webkit",
            kind="counterexample",
            id=THREE,
        )
        review.service(self.rows, [item, pair("assertions", "counterexample", "case")], "services")
        info = list(review.compact(self.rows))[2]
        self.assertEqual(info["A"]["services"], {"counterexample": "W"})
        self.assertNotIn("services", info["B"])

    def test_negative_case_does_not_relabel_its_ordinary_browser_checks(self):
        item = dict(record="W", case="example", run=2, group="A", line=1, engine="webkit")
        records = [
            dict(item, kind="browser", id=ONE),
            dict(item, kind="negative", id=TWO),
            pair("assertions", "negative-checks", "case"),
        ]
        review.service(self.rows, records, "services")
        one, two, _ = review.compact(self.rows)
        self.assertEqual(one["A"]["services"], {"browser": "W", "case/negative-checks": "W"})
        self.assertEqual(two["A"]["services"], {"negative": "W", "case/negative-checks": "W"})

    def test_original_only_service_counterexamples_never_become_candidate_attempts(self):
        for engine in ("chromium", "firefox", "webkit"):
            for viewport in ("default", "narrow"):
                case = "report-early-end-" + viewport
                record = dict(
                    record="W",
                    case=case,
                    engine=engine,
                    id=THREE,
                    group="A",
                    kind="counterexample",
                    run=1,
                    line=1,
                )
                results = dict(
                    record="pair",
                    case=case,
                    engine=engine,
                    A={"latest": "counterexample", "attempts": [[1, 1, "counterexample"]]},
                    B={"latest": "absent"},
                )
                review.service(self.rows, [record, results], "services")
                with self.assertRaises(ValueError):
                    review.service(self.rows, [record | {"group": "B"}, results], "services")
        info = list(review.compact(self.rows))[2]
        self.assertEqual(info["A"]["services"], {"counterexample": "CFW"})
        self.assertNotIn("services", info["B"])
        with self.assertRaises(ValueError):
            review.service(self.rows, [results | {"case": "clients-default"}], "services")
        with self.assertRaises(ValueError):
            review.service(self.rows, [results | {"case": "unknown"}], "services")

    def test_unknown_ids_engines_duplicate_and_missing_interactions_are_rejected(self):
        for key in ("other", "duplicate", "short", "missing"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                events = browser(set())
                if key == "other":
                    events["node"][0]["id"] = "W19-346"
                if key == "duplicate":
                    events["webkit"].append(events["webkit"][0])
                if key == "short":
                    events["chromium"].pop()
                if key == "missing":
                    events.pop("firefox")
                review.browser(self.rows, "B", events)
        with self.assertRaises(ValueError):
            review.service(self.rows, [anchor("W19-346"), pair()], "replay")
        with self.assertRaises(ValueError):
            review.service(self.rows, [anchor(ONE), pair() | {"B": {"attempts": []}}], "replay")

    def test_input_names_cannot_escape_the_selected_lab(self):
        lab = Path("lab")
        self.assertEqual(review.directory(lab, "example"), lab / ".local" / "example")
        for bad in ["", ".", "..", "../lab2", "/lab2", "lab/part", None]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                review.directory(lab, bad)

    def test_manifest_requires_explicit_run_lists_and_retry_pairs(self):
        original = manifest()
        del original["B"]["retry"]
        review.validate_manifest(original)
        for field, value in (
            ("lab", "/tmp/lab"),
            ("lab", ".local/../other"),
            ("unexpected", []),
            ("browser", None),
            ("browser", {"fe-a": True}),
            ("browser", "fe-a"),
            ("browser", ["fe-a", ".local/fe-a"]),
            ("browser", ["fe-../other"]),
            ("services", []),
            ("services", "fe11-A-x"),
            ("services", ["fe11-B-x"]),
            ("replay", [1]),
            ("replay", ["fe13-replay-A-x"] * 2),
            ("retry", None),
            ("retry", ["ab"]),
            ("retry", [["fe-tasks-a"]]),
            ("retry", [["fe-tasks-a", "fe-other"]]),
        ):
            bad = manifest()
            bad["A"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                review.validate_manifest(bad)
        with self.assertRaises(ValueError):
            json.loads('{"A":{"browser":null,"browser":[]}}', object_pairs_hook=review.unique_object)

    def test_node_once_mixed_and_browser_per_engine_with_original_outcomes(self):
        for group, count in (("A", 31), ("B", 57)):
            runs = batch(group)
            self.assertEqual(len(runs), count + 6)
            runs["operations-webkit"]["state"] = "failed"
            runs["domain-chromium"]["engine"] = "firefox"
            totals, scopes = review.coverage(review.ROOT, runs, group)
            self.assertEqual(sum(totals.values()), 3 * 215)
            self.assertEqual(scopes["domain"], "N")
            self.assertEqual(scopes["operations"], "CFW")
            if group == "B":
                self.assertEqual(scopes["http"], "CFW")
                self.assertEqual(scopes["runtime"], "N")
            for name in runs:
                if runs[name]["suite"] in ("history", "workspace"):
                    continue
                with self.subTest(group=group, name=name), self.assertRaises(ValueError):
                    review.group_selection(group, {k: v for k, v in runs.items() if k != name})
        with self.assertRaises(ValueError):
            review.group_selection("B", batch("A"))
        with self.assertRaises(ValueError):
            review.group_selection("A", batch("B"))

    def test_duplicate_engine_and_diagnostic_cannot_replace_a_missing_suite(self):
        runs = batch("B")
        runs["second"] = runs["http-firefox"]
        runs["http-webkit"]["diagnostic"] = "partial"
        with self.assertRaises(ValueError):
            review.coverage(review.ROOT, runs, "B")
        minimal = {k: run for k, run in runs.items() if run["suite"] in ("history", "workspace")}
        with self.assertRaises(ValueError):
            review.coverage(review.ROOT, minimal, "B")

    def test_suite_selection_needs_all_files_and_an_unfiltered_workspace_per_engine(self):
        runs = batch("A")
        runs["webkit"]["filtered"] = True
        with self.assertRaises(ValueError):
            review.coverage(review.ROOT, runs, "A")
        runs["webkit"]["filtered"] = False
        runs["full-chromium"]["args"] += ["--match", "admin.test.mjs"]
        with self.assertRaises(ValueError):
            review.coverage(review.ROOT, runs, "A")


if __name__ == "__main__":
    unittest.main()
