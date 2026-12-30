"""Offline invariants for 014. Never launch browsers, Web or services."""

from copy import deepcopy
import json
import unittest

from batch import ROOT, git
import check_014 as now
import check_014_callers as callers
import check_014_prior as old
import check_014_results as proof
from scripts.build.common import read


class UploadIncrement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.books = {k: read(now.PUBLIC / (k + ".json")) for k in proof.BOOKS}
        cls.workspace = cls.books["upload-controls"]["lanes"]
        cls.directory = cls.books["upload-destination"]["lanes"]["directory"]

    def test_frozen_versions_and_observer(self):
        fix = git(ROOT, "show", f"{now.FIX}:rust-{now.PATH}/{now.SUITE}")
        self.assertEqual(fix, git(ROOT, "show", f"{now.BRANCH}:rust-{now.PATH}/{now.SUITE}"))
        self.assertNotEqual(fix, old.original())
        with self.assertRaises(ValueError):
            now.projection(old.original())
        current = now.projection(fix)
        self.assertEqual(current.count(b"assert."), fix.count(b"assert."))
        self.assertLess(current.rindex(b"assert."), current.index(b"console.log('CHECK014"))
        control = callers.projection()
        self.assertIn(old.original().splitlines()[211], control)
        self.assertIn(old.original().splitlines()[204], control)
        self.assertNotIn(b"refreshOnly", control)
        self.assertEqual(control.count(b"assert."), old.original().count(b"assert."))

    def test_no_extra_cases_or_services(self):
        self.assertEqual(now.profiles("directory"), now.lab.profiles("directory"))
        self.assertEqual(len(now.profiles("directory")), 12)
        for key in now.profiles("directory"):
            self.assertEqual(now.arguments("directory", key), now.lab.arguments("directory", key))
        for module, lane, expected in ((now, "mock", 129), (old, "prior", 36), (callers, "callers", 12)):
            with self.subTest(lane=lane):
                self.assertEqual(sum(len(proof.titles(k)) for k in module.profiles(lane)), expected)
                for label in module.profiles(lane):
                    self.assertEqual(label[0], "B")
                    self.assertEqual(module.arguments(lane, label)[1][0], "node")
        for lane, key in (
            ("mock", "D-node-order"),
            ("directory", "B-webkit-desktop-late"),
            ("scope", "B-chromium-desktop-preview-flag"),
        ):
            with self.assertRaises(ValueError):
                now.arguments(lane, key)

    def test_public_records_and_same_group_pin(self):
        for key, data in self.books.items():
            proof.validate(key, data)
        changed = deepcopy(self.books["upload-destination"]["source"])
        changed["groups"]["D"]["service"] = now.reviewed("013")[1]["groups"]["D"]["binarySha256"]
        with self.assertRaises(ValueError):
            proof.validate_source(changed)
        changed = deepcopy(self.books["upload-destination"]["source"])
        changed["groups"]["B"]["served"]["compressedSha256"] = "0" * 64
        with self.assertRaises(ValueError):
            proof.validate_source(changed)

    def test_order_and_method_are_both_required(self):
        traces = self.workspace["mock"]["first"]["results"]["B-chromium-trace"]["trace"]
        before, between, other, cancel, stable, refresh = traces
        self.assertEqual(refresh["methods"], [proof.COMMAND])
        for source, change in (
            (before, {"methods": [proof.COMMAND, proof.COMMAND]}),
            (before, {"wire": ["GET"]}),
            (between, {"order": [[1, 3], [2, 4], [5, 6]]}),
            (between, {"order": [[1, 2], [3, 5], [4, 6]]}),
            (other, {"directories": ["old"]}),
            (cancel, {"directories": ["old"]}),
            (stable, {"receipts": [9]}),
            (stable, {"missingWireBody": 1}),
            (refresh, {"wire": ["GET", "GET"]}),
            (refresh, {"note": "unrelated"}),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                proof.validate_trace("chromium", source["event"], source | change)

    def test_tap_selector_and_no_free_text(self):
        label = "B-node-order"
        lines = [
            "TAP version 13",
            *[f"ok {i} - {name}" for i, name in enumerate(proof.ORDER, 1)],
            "1..3",
            "# tests 3",
            "# pass 3",
            "# fail 0",
            "# skipped 0",
            "# todo 0",
            "# cancelled 0",
        ]
        text = "\n".join(lines)
        row = proof.mock("mock", label, 0, text + "\n# ignored-private-data", {})
        self.assertNotIn("ignored-private-data", json.dumps(row))
        for bad in (
            text.replace("neither", "directory"),
            text.replace("1..3", "1..2"),
            text.replace("ok 2", "ok 1"),
            text.replace("pass 3", "pass 2").replace("skipped 0", "skipped 1"),
        ):
            with self.assertRaises(ValueError):
                proof.mock("mock", label, 0, bad, {})

    def test_historical_failure_and_timeout_are_distinct(self):
        prior = self.workspace["prior"]
        row = prior["first"]["results"]["B-chromium-prior2"]
        self.assertEqual(
            row["differences"], [dict(index=1, kind="sequence", expected=["GET"], actual=["GET", "GET"])]
        )
        self.assertEqual(row["trace"], [])
        control = self.workspace["callers"]["retry"]["results"]["B-chromium-callers2"]
        self.assertEqual(
            control["differences"],
            [dict(index=3, kind="thread-notice-timeout", originalLine=205, timeoutMs=7000)],
        )
        self.assertEqual(control["trace"][2]["methods"], [proof.COMMAND])
        changed = deepcopy(self.workspace["callers"]["first"]["results"]["B-chromium-callers1"])
        changed["trace"][2]["wire"].pop()
        with self.assertRaises(ValueError):
            proof.validate_mock(changed["label"], changed)

    def test_first_and_retry_must_not_merge(self):
        for lane, attempts in (
            ("directory", self.directory),
            ("prior", self.workspace["prior"]),
            ("callers", self.workspace["callers"]),
        ):
            for change in (
                {"first": attempts["first"]},
                {"first": attempts["retry"], "retry": attempts["first"]},
                {"first": attempts["first"], "retry": attempts["first"]},
            ):
                with self.assertRaises(ValueError):
                    proof.validate_attempts(lane, change)
        tampered = deepcopy(self.workspace["mock"])
        tampered["first"]["results"]["B-firefox-1"]["log"] = "0" * 64
        with self.assertRaises(ValueError):
            proof.validate_attempts("mock", tampered)

    def test_success_notice_does_not_imply_original_destination(self):
        for case in ("first", "retry"):
            for group in "BD":
                key = f"{group}-chromium-desktop-late"
                row = self.directory[case]["results"][key]
                self.assertEqual(row["exit"], 0)
                self.assertEqual(row["page"]["statuses"], [201])
                self.assertTrue(row["page"]["successNotice"])
                self.assertEqual(row["host"]["changedExact"], 1)
                self.assertEqual(row["result"], "changed-directory")
                with self.assertRaises(ValueError):
                    proof.validate_row("directory", key, row | dict(result="stable-original"), None)


if __name__ == "__main__":
    unittest.main()
