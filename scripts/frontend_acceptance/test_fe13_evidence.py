"""Offline tests for combining FE13 observations. No fake browser or service is granted a pass."""

from pathlib import Path
import unittest

import fe13_evidence as review

ONE, TWO, THREE = "W01-001", "W01-002", "W01-003"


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


def anchor(wid, run=2, group="A", **extra):
    return dict(
        record="check",
        job="example",
        run=run,
        group=group,
        line={1: 2, 2: 1}[run],
        engine="webkit",
        kind="assertion",
        w=wid,
        **extra,
    )


class EvidenceTests(unittest.TestCase):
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
        self.assertEqual(summary["A"]["noAnchor"]["interactions"], 1)
        self.assertEqual(next(review.compact(self.rows))["B"]["web"], {"直接": "N", "未测": "CFW"})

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

    def test_suite_selection_needs_all_files_and_an_unfiltered_workspace_per_engine(self):
        runs = {}
        for engine in ("chromium", "firefox", "webkit"):
            runs[engine] = dict(engine=engine, suite="workspace", args=["--conditions"], filtered=False)
            runs["full-" + engine] = dict(
                engine=engine, suite="history", args=["--cases", "--conditions"], filtered=False
            )
        self.assertEqual(sum(review.coverage(review.ROOT, runs).values()), 3 * 215)
        runs["webkit"]["filtered"] = True
        with self.assertRaises(ValueError):
            review.coverage(review.ROOT, runs)
        runs["webkit"]["filtered"] = False
        runs["full-chromium"]["args"] += ["--match", "admin.test.mjs"]
        with self.assertRaises(ValueError):
            review.coverage(review.ROOT, runs)


if __name__ == "__main__":
    unittest.main()
