"""Offline checks only, including false positives and attribution across experiments."""

from copy import deepcopy
import json
from unittest import TestCase

from batch import ROOT
from preflight_probe import BROWSER, SCRIPT
from preflight_probe_controls import cases, patch, transformed
from preflight_probe_report import (
    ERROR,
    RACE,
    check,
    check_log,
    first_record,
    identity,
    read,
)


def reference():
    return read(ROOT / "docs/acceptance/014/preflight.json")


class PreflightTests(TestCase):
    def test_old_reproduced_and_original_failure_kept(self):
        report = reference()
        check(report, "014", "D")
        self.assertEqual(report["first"], first_record())
        self.assertIsNone(report["first"]["peerStdoutEof"])
        self.assertIsNone(report["first"]["turnStarts"])
        self.assertIsNone(report["first"]["reads"])
        self.assertEqual(report["attempts"]["old-cancel"]["exit"], 1)
        self.assertEqual(report["attempts"]["amended-cancel"]["exit"], 0)
        with self.assertRaises(ValueError):
            check(dict(report, first=None), "014", "D")

    def test_independent_receipts_same_new_web(self):
        new = [read(ROOT / f"docs/acceptance/015/preflight-{group}.json") for group in ("B", "D")]
        for group, report in zip(("B", "D"), new, strict=True):
            check(report, "015", group)
            self.assertIsNone(report["first"])
            self.assertNotEqual(reference()["fixtures"][BROWSER], report["fixtures"][BROWSER])
            self.assertEqual(reference()["fixtures"][SCRIPT], report["fixtures"][SCRIPT])
        left, right = new
        self.assertNotEqual(left["run"], right["run"])
        self.assertEqual(left["web"], right["web"])
        self.assertNotEqual(left["web"], reference()["web"])
        self.assertEqual(left["fixtures"], right["fixtures"])
        self.assertEqual({r["runtime"]["playwright"] for r in new}, {reference()["runtime"]["playwright"]})
        with self.assertRaises(ValueError):
            check(right, "015", "B")

    def test_prior_failed_get_is_not_an_injected_abort(self):
        report = read(ROOT / "docs/acceptance/015/preflight-B.json")
        first = report["attempts"]["amended-normal"]["observations"][0]
        self.assertEqual(
            [first[k] for k in ("reads", "requestFailed", "injectedAbort", "selected", "selectedStatus")],
            [2, 1, 0, 2, 200],
        )
        for key, value in (("injectedAbort", 1), ("selected", 1), ("selectedRequestFailed", True)):
            altered = deepcopy(report)
            altered["attempts"]["amended-normal"]["observations"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(altered, "015", "B")

    def test_no_test_replacement_or_extra_effects(self):
        for name, field, altered in [
            ("suite", "tests", 1),
            ("single", "exit", 1),
            ("old-cancel", "exit", 0),
            ("amended-cancel", "fixtures", {}),
            ("old-wrong", "failure", None),
        ]:
            report = reference()
            report["attempts"][name][field] = altered
            with self.subTest(name=name), self.assertRaises(ValueError):
                check(report, "014", "D")
        for name, index, key, value in [
            ("old-cancel", 0, "selected", 2),
            ("old-cancel", -1, "eof", False),
            ("amended-cancel", 0, "reads", 1),
            ("amended-cancel", 0, "sameVersion", False),
            ("amended-cancel", -1, "starts", 3),
            ("amended-wrong", 1, "same", True),
            ("old-wrong", -1, "starts", False),
        ]:
            report = reference()
            report["attempts"][name]["observations"][index][key] = value
            with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                check(report, "014", "D")

    def test_valid_fixture_keeps_gate_and_version_checks(self):
        pins = identity("014", "D")[1]
        for name in cases("controls"):
            parts = transformed(name, pins)
            js = parts[BROWSER].decode()
            compile(parts[SCRIPT], SCRIPT, "exec")
            self.assertEqual(set(parts), {SCRIPT, BROWSER})
            self.assertIn("assert.equal(stale.inputVersion, snapshot.inputVersion)", js)
            self.assertIn("assert.deepEqual(posts, [stale, peer, retry])", js)
            self.assertIn("assert_starts(peer, retry)", parts[SCRIPT].decode())
            self.assertIn("gate.resolve(true)", js)
            self.assertEqual("['read', 200, 'send']" in js, name.startswith("amended-"))
        with self.assertRaises(ValueError):
            patch("", "", "normal")

    def test_json_error_does_not_prove_null_preflight(self):
        name = "old-cancel"
        js = transformed(name, identity("014", "D")[1])[BROWSER]
        trial = reference()["attempts"][name]

        def mark(stage):
            return "INT063:" + json.dumps(stage)

        first, last = deepcopy(trial["observations"])
        first["selectedCancelled"] = first.pop("selectedRequestFailed")
        first["cancellations"] = first.pop("requestFailed")
        first["aborted"] = first.pop("injectedAbort")
        row = trial["failure"]["fixtureLine"]
        sample = "\n".join(
            [
                mark(first),
                "AssertionError [ERR_ASSERTION]",
                "  assert.ok(preflight)",
                f"    at sendRace (browser-receipts.mjs:{row}:12)",
                "  actual: null,",
                mark(last),
                "ERROR: " + RACE,
                "  event = json.loads(first_line)",
                ERROR,
                "Ran 1 test in 1.111s",
                "FAILED (errors=1)",
            ]
        )
        self.assertEqual(check_log(name, 1, sample, js)["failure"], trial["failure"])
        for word in ("assert.ok(preflight)", "actual: null,", "browser-receipts.mjs", mark(last), ERROR):
            with self.subTest(omitted=word), self.assertRaises(ValueError):
                check_log(name, 1, sample.replace(word, ""), js)

    def test_never_accept_missing_or_skipped_suites(self):
        valid = "Ran 6 tests in 2.405s\n\nOK\n"
        self.assertEqual(check_log("suite", 0, valid, b"")["tests"], 6)
        for sample in (
            valid * 2,
            valid.replace("6 tests", "1 test"),
            valid.replace("OK", "OK (skipped=1)"),
            "ERROR: x\n" + valid,
        ):
            with self.assertRaises(ValueError):
                check_log("suite", 0, sample, b"")
