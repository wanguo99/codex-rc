"""Offline 014 reconciliation and counterexamples for misleading matches."""

import json
import unittest

from batch import FE
from frontend_feedback import build, render
from frontend_feedback_runs import markers, rows_for
from frontend_feedback_sources import (
    PINS,
    PROGRESS,
    TICKETS,
    batch,
    catalog,
    declarations,
    evidence,
    number,
    read,
    validate_ref,
)
from frontend_feedback_special import extra_file, navigation, upload_summary


class Feedback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(render(build()))
        cls.rows = cls.report["items"]
        cls.fe = cls.report["frontend"]
        cls.cases = cls.report["browser"]["cases"]
        cls.extra = cls.report["relatedFiles"]

    def test_scope(self):
        self.assertEqual(list(self.rows), list(map(number, TICKETS)))
        self.assertEqual(self.report["scope"]["priority"], {"P0": 2, "P1": 3, "P2": 21})
        self.assertEqual(
            self.report["scope"]["withoutSharedResult"],
            list(map(number, [9, 12, 23, 32, 33, 38, 43, 45, 57])),
        )
        self.assertFalse(any("closed" in d or "passed" in d for d in self.rows.values()))
        self.assertEqual(self.fe["summary"]["citations"], 1552)
        self.assertEqual(self.fe["summary"]["issueCitations"], 155)

    def test_edited_feedback_is_rejected(self):
        text = read(PINS[FE], PROGRESS + "feedback.md").decode().splitlines()
        products = catalog()
        for source in (text[:16] + text[17:], text + [text[16]]):
            with self.assertRaises(ValueError):
                declarations(source, products)
        for old, new in (("P2", "P1"), ("W08-121", "W08-122"), ("F09-024", "F09-025")):
            source = text.copy()
            source[16] = source[16].replace(old, new)
            with self.assertRaises(ValueError):
                declarations(source, products)
        with self.assertRaises(ValueError):
            validate_ref(PROGRESS + "feedback.md:100-1000000", PINS[FE], PINS[FE])

    def test_reported_scope_and_product_mapping_are_distinct(self):
        self.assertEqual(self.rows["INT-008"]["scope"]["ownersByW"]["W16-230"], ["F11-023", "F12-013"])
        self.assertEqual(self.rows["INT-044"]["scope"]["additionalF"], ["F18-003"])
        self.assertEqual(self.rows["INT-035"]["scope"]["noDirectW"], ["F11-002", "F11-006", "F16-011"])
        self.assertEqual(self.rows["INT-050"]["scope"]["notLinkedHere"], ["F21-034", "F21-040"])
        self.assertEqual(self.rows["INT-008"]["frontend"]["relatedIssues"], [])
        self.assertEqual(self.rows["INT-044"]["priority"], "P1")
        self.assertEqual(self.fe["issues"]["FE13-I047"]["priority"], "P0")

    def test_new_fixture_is_not_a_prior_run(self):
        self.assertEqual(self.fe["revisions"]["5cf8d78d"]["ancestorIn"], ["014"])
        self.assertEqual(self.fe["revisions"]["2a380d0d"]["ancestorIn"], ["013", "014"])
        rows = [self.fe["results"][str(i)] for i in self.rows["INT-056"]["frontend"]["mentions"]]
        self.assertEqual({r["id"] for r in rows}, {"W16-160", "W16-162", "W16-186", "W16-191"})
        self.assertTrue(
            all(r["group"] == "rust-mock" and r["testCommit"].startswith("5cf8d78d") for r in rows)
        )
        self.assertEqual(self.rows["INT-055"]["frontend"]["relatedIssues"], ["FE13-I080"])

    def test_marker_must_be_a_complete_identifier(self):
        self.assertEqual(markers(["notW15-165", "W15-1659"]), set())
        self.assertEqual(markers(["W15-165.followup1", "FE13.detached.W17-086"]), {"W15-165", "W17-086"})
        self.assertEqual(
            self.cases["catalog-round"]["010/priority.jsonl"]["stops"]["340"],
            ["D", "firefox", "touch", "FE4.batch.cold"],
        )
        self.assertNotIn(
            "340", self.cases["catalog-round"]["010/priority.jsonl"]["checks"]["W10-153.archive"]
        )
        self.assertEqual(self.cases["history-spec"]["007/lifecycle.jsonl"]["groups"]["B"][:2], [0, 6])

    def test_replay_preserves_original(self):
        files = ["010/engineering-B" + suffix + ".json" for suffix in ("", "-repeat", "-third")]
        self.assertEqual([self.extra[p]["status"] for p in files], ["failed", "failed", "verified"])
        self.assertEqual(self.extra[files[0]]["tap"]["fe13"]["failedTests"], [319])
        self.assertEqual(self.extra["009/selected-services.json"]["late"], [["initial", 1], ["repeat", 1]])
        self.assertEqual(
            self.cases["goalcheck-dismissed"]["013/dismiss-again.jsonl"]["groups"]["D"][:2], [0, 1]
        )
        self.assertEqual(
            self.cases["current-return-now"]["010/retests/strict-return.json"]["groups"]["D"][:2], [0, 2]
        )
        self.assertEqual(self.extra["010/plan-apply.json"]["D-immediate"], [True, 2])

    def test_cross_group_and_mismatched_repeat_rejected(self):
        path = "010/retests/strict-return.json"
        inputs = evidence(path)
        inputs["compared"][0]["first"] += 1
        with self.assertRaises(ValueError):
            rows_for(path, json.dumps(inputs))
        path = "010/engineering-B-third.json"
        inputs = evidence(path)
        inputs["binarySha256"] = "0" * 64
        with self.assertRaises(ValueError):
            extra_file(path, "engineering", inputs)

    def test_navigation_separates_pilot_and_repeat(self):
        self.assertEqual(self.extra["013/navigation-pilot.json"]["excluded"], 6)
        self.assertEqual(self.extra["013/navigation-stream.json"]["retest"]["B-body-cancel"], [0, 2])
        for key, value in (("run", "different"), ("view", "unknown")):
            a = evidence("013/navigation-reader.json")
            a["retest"][0][key] = value
            with self.assertRaises(ValueError):
                navigation(a, batch("013"))

    def test_coverage_counts_are_independent(self):
        series = self.report["browser"]
        self.assertEqual(series["scannedRows"], 11397)
        self.assertEqual((len(series["files"]), len(series["cases"]), len(self.extra)), (187, 54, 68))
        self.assertEqual(series["files"]["010/retests/preflight-request.json"]["rows"], 0)
        self.assertEqual(self.extra["010/completion-groups.json"]["countedAnswers"], {"B": 6})
        self.assertEqual(self.extra["010/engineering-B-repeat.json"]["pythonAfterServe"], "not-run")
        self.assertEqual(self.extra["010/engineering-B-repeat.json"]["controls"], [[0, "passed"]] * 2)
        self.assertEqual(self.extra["007/order-observation.json"]["Rust-saved"], [True, 0, 1])
        self.assertEqual(self.extra["007/order-observation.json"]["Rust-failed"], [True, 0, 0])

    def test_moved_file_requires_bytes_and_successful_receipt(self):
        self.assertEqual(self.extra["011/navigation.json"]["retest"]["B-upload-late-overflow"], [0, 6])
        first = evidence("010/upload-destination.json")
        row = first["attempts"][0]["A-chromium-desktop-visible"]
        row["page"]["statuses"] = [409]
        with self.assertRaises(ValueError):
            upload_summary(first)
        row["page"]["statuses"] = [201]
        row["host"]["changedExact"] = 0
        with self.assertRaises(ValueError):
            upload_summary(first)
        doc = evidence("012/scope-and-upload.json")
        next(iter(doc["lanes"]["select"]["retry"]["results"].values()))["files"]["replacement"] = 0
        with self.assertRaises(ValueError):
            upload_summary(doc)

    def test_unobserved_attempt_and_later_wrong_directory(self):
        records = self.extra["012/upload-destination.json"]
        self.assertEqual(records["directory-first"]["groups"]["D-late"], {"unobserved": 1})
        self.assertEqual(records["directory-retry"]["groups"]["D-late"], {"changed-directory": 1})
        a = evidence("012/scope-and-upload.json")
        a["lanes"]["scope"]["first"]["counts"]["passed"] += 1
        with self.assertRaises(ValueError):
            upload_summary(a)


if __name__ == "__main__":
    unittest.main()
