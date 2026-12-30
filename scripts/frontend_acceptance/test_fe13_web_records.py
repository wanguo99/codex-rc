"""Web batch projections retain TAP ordinals without assigning failures to any W."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe13_web_records as review
from fe13_web_records import encoded, sha

PRIVATE = "private-name:/tmp/secret-title"
ONE, TWO = "W01-001", "W01-002"
NODE = "frontend/tests/http-transport.mjs:8"
SITE = "frontend/tests/history.mjs:5"


def run(token, state, engine="chromium", suite="history", tests=3):
    item = dict(
        sha256=token * 64,
        suite=suite,
        engine=engine,
        state=state,
        eligible=state == "complete",
        exitCode=int(state == "failed"),
        observedLines={engine: 1, "node": 1},
        inputSha256="a" * 64,
        titlesSha256="b" * 64,
        args=[PRIVATE],
        logs={PRIVATE: "x"},
    )
    if tests:
        statuses = {"complete": [], "failed": ["skip", "fail"], "skipped": ["skip"]}[state]
        item["exceptions"] = [
            dict(no=i, status=s, outputLine=i * 5, title=PRIVATE, entry=PRIVATE, stop=PRIVATE)
            for i, s in enumerate(statuses, 1)
        ]
        item["totals"] = dict(
            tests=tests,
            suites=0,
            fail=statuses.count("fail"),
            skipped=statuses.count("skip"),
            cancelled=0,
            todo=0,
            **{"pass": tests - len(statuses)},
        )
    return item


class WebRecordTests(unittest.TestCase):
    def setUp(self):
        self.observed = {
            ONE: dict(
                id=ONE,
                A=dict(web={"直接": "C", "ineligibleOnly": "N", "未测": "FW"}),
                B=dict(web={"未测": "CFWN"}),
            ),
            TWO: dict(
                id=TWO, A=dict(web={"ineligibleOnly": "F", "未测": "CWN"}), B=dict(web={"未测": "CFWN"})
            ),
        }
        self.runs = {
            PRIVATE: run("1", "failed"),
            "skip": run("2", "skipped", "firefox"),
            "retry": dict(run("3", "complete"), replayOf=PRIVATE),
        }
        self.report = dict(runs=self.runs, source=dict(group="A"), summary={}, selected=True)
        self.links = {k: [dict(id=wid, level="未测") for wid in (ONE, TWO)] for k in review.evidence.CORES}
        self.links["chromium"][0].update(
            level="直接",
            hits=dict(a=[["retry", SITE]]),
            ineligibleHits=dict(a=[[PRIVATE, SITE], [PRIVATE, SITE]]),
        )
        self.links["node"][0].update(level="间接", ineligibleHits=dict(a=[[PRIVATE, NODE]]))
        self.links["firefox"][1].update(level="间接", ineligibleHits=dict(a=[["skip", SITE]]))
        self.rows = self.project()
        self.rows.extend(
            review.project(
                dict(
                    self.report,
                    source=dict(group="B"),
                    runs={
                        "other": run("4", "failed", suite="receipts", tests=0),
                        "pure": run("5", "complete", suite="domain"),
                    },
                ),
                {k: [dict(id=w, level="未测") for w in (ONE, TWO)] for k in review.evidence.CORES},
                self.observed,
            )
        )
        self.summary = dict(
            checkout="c" * 40, indexSha256=sha(b"".join(map(encoded, self.observed.values()))), groups={}
        )
        for g, digits, states in [
            ("A", "123", dict(failed=1, skipped=1, complete=1)),
            ("B", "45", dict(failed=1, complete=1)),
        ]:
            self.summary["groups"][g] = dict(
                manifestDigest=sha(encoded([k * 64 for k in digits])),
                runStates=states,
                historyFiles={},
                suiteSelections={} if g == "A" else dict(receipts="C", domain="N"),
            )

    def project(self):
        return review.project(self.report, self.links, self.observed)

    def encode(self):
        return review.encode(encoded(self.summary), self.observed, self.rows)

    def test_all_batches_keep_tap_ordinals_retries_and_runtime_without_titles_or_paths(self):
        data = self.encode()
        self.assertNotIn(b"/", data)
        self.assertNotIn(PRIVATE.encode(), data)
        header, rows = review.load(data, encoded(self.summary), self.observed)
        self.assertEqual(header["counts"]["A"], dict(tapFailed=1, tapSkipped=2, nonTapFailed=0))
        self.assertEqual(header["counts"]["B"]["nonTapFailed"], 1)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["exceptions"], [[1, "skip", 5], [2, "fail", 10]])
        self.assertEqual(rows[0]["ineligibleHits"], dict(chromium=[ONE], node=[ONE]))
        self.assertEqual(rows[2]["replayOf"], "1" * 64)
        self.assertEqual(rows[4]["engine"], "node")
        self.assertIn("直接", self.observed[ONE]["A"]["web"])

    def test_omitted_or_mixed_run_and_ineligible_hits_are_rejected(self):
        for row, field, value in (
            (self.rows[0], "sha256", "0" * 64),
            (self.rows[0], "state", "complete"),
            (self.rows[0], "eligible", True),
            (self.rows[0], "title", PRIVATE),
            (self.rows[0], "engine", "node"),
            (self.rows[0], "suite", PRIVATE),
            (self.rows[0], "ineligibleHits", dict(chromium=[ONE])),
            (self.rows[1], "ineligibleHits", dict(firefox=[ONE])),
            (self.rows[1], "ineligibleHits", dict(firefox=[TWO, TWO])),
            (self.rows[2], "ineligibleHits", dict(chromium=[ONE])),
            (self.rows[2], "replayOf", "4" * 64),
            (self.rows[2], "tests", 2),
            (self.rows[0], "replayOf", "1" * 64),
            (self.summary["groups"]["A"], "runStates", dict(complete=3)),
            (self.summary, "indexSha256", "e" * 64),
        ):
            with self.subTest(field=field), patch.dict(row, {field: value}), self.assertRaises(ValueError):
                self.encode()
        self.rows.pop()
        with self.assertRaisesRegex(ValueError, "manifests"):
            self.encode()

    def test_group_manifests_cannot_share_one_browser_receipt(self):
        self.rows[3]["sha256"] = "1" * 64
        self.summary["groups"]["B"]["manifestDigest"] = sha(encoded(["1" * 64, "5" * 64]))
        with self.assertRaisesRegex(ValueError, "Repeated Web run"):
            self.encode()

    def test_required_suite_and_eligible_observation_must_have_a_matching_runtime(self):
        with (
            patch.dict(self.rows[4], suite="assets"),
            self.assertRaisesRegex(ValueError, "Missing Web suite"),
        ):
            self.encode()
        with patch.dict(self.rows[2], eligible=False), self.assertRaisesRegex(ValueError, "No eligible"):
            self.encode()
        with (
            patch.dict(self.summary["groups"]["A"], historyFiles=dict(chromium=215)),
            self.assertRaisesRegex(ValueError, "Missing Web suite"),
        ):
            self.encode()

    def test_tap_partial_duplicate_or_unknown_outcome_is_rejected(self):
        for exceptions in (
            [],
            {},
            [[1, "fail", 0]],
            [[1, "fail", 1]],
            [[3, "fail", 8]],
            [[1, "skip", 4], [2, "fail", 6]],
            [[True, "fail", 2]],
            [[4, "fail", 22]],
            [[1, PRIVATE, 3]],
            [[1, "fail", 4, PRIVATE]],
            [[1, "fail", 4], [1, "skip", 12]],
        ):
            with (
                self.subTest(exceptions=exceptions),
                patch.dict(self.rows[0], exceptions=exceptions),
                self.assertRaises(ValueError),
            ):
                self.encode()
        with patch.dict(self.runs[PRIVATE]["totals"], fail=0), self.assertRaisesRegex(ValueError, "totals"):
            self.project()

    def test_raw_group_scope_and_replay_identity_cannot_move(self):
        with (
            patch.dict(self.runs["retry"], inputSha256="0" * 64),
            self.assertRaisesRegex(ValueError, "selection"),
        ):
            self.project()
        hits = self.links["node"][0]["ineligibleHits"]
        for pair in (["retry", NODE], [PRIVATE, SITE]):
            with patch.dict(hits, a=[pair]), self.assertRaisesRegex(ValueError, "runtime"):
                self.project()
        with (
            patch.dict(self.links["chromium"][0], level="未测"),
            self.assertRaisesRegex(ValueError, "observation"),
        ):
            self.project()

    def test_published_input_and_projection_bytes_are_bound(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        path = folder / ".local/export"
        with patch.object(review.web, "ROOT", folder):
            review.web.publish(path, self.report, self.links, include_compact=True)
        self.assertEqual(review.audit(path), (self.report, self.links))
        with (path / "node.jsonl").open("ab") as output:
            output.write(b"\n")
        with self.assertRaisesRegex(ValueError, "runtime"):
            review.audit(path)
        (path / "compact.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "compact"):
            review.audit(path)
        data = self.encode()
        with self.assertRaises(ValueError):
            review.load(data, encoded(self.summary) + b" ", self.observed)
        with self.assertRaises(ValueError):
            review.load(data.replace(b'"tests":3', b'"tests":4', 1), encoded(self.summary), self.observed)
