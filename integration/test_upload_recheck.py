"""Prevent unrelated control replies or partial receipts from satisfying the upload gates."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from upload_controls_recheck import receipt, roster
from upload_recheck import CASES, assess, install, main, safe_trace
from upload_recheck_results import details


def sample(case, touch=False):
    row = dict(case=case, passed=True, view="touch" if touch else "desktop")
    live = case.startswith("live-")
    scoped = case.startswith(("scoped-", "ready-", "settled-"))
    expired = scoped or case.startswith("expired-")
    wire = [("H086", 200), ("H101", 201), ("H086", 200)]
    labels = ["INT.upload.control", "INT.upload.follow"]
    if case.startswith(("ready-", "settled-")):
        labels.append("INT.upload.ready")
    if case.startswith("settled-"):
        labels.append("INT.upload.idle")
    if expired:
        upload = case.endswith("-upload")
        wire = [("H086", 200), ("H101", 401)] if upload else [("H086", 401)]
        wire.append(("H027", 200))
        if scoped:
            wire.insert(0, ("H086", 200))
            labels.append("INT.upload.caller")
        labels += ["INT.upload.expiryOrder"]
        labels += (
            ["INT.upload.H101.401", "W16-214"] if upload else ["INT.upload.H086.401", "INT.upload.beforeH101"]
        )
    else:
        labels += ["INT.upload.H101.201", "INT.upload.preflight"]
        key = "W17-220" if case.endswith("-enter") else "W17-219" if touch else "W17-218"
        if live:
            wire.append(("H096", 200))
            labels += ["INT.upload.H096", "INT.upload.receipt", key]
        else:
            labels += ["INT.upload.denied", "INT.upload.denied." + key]
    viewport = {"width": 390, "height": 844} if touch else {"width": 1360, "height": 840}
    report = dict(
        checks=[
            dict(id=key, input="touch" if touch else "mouse", viewport=viewport)
            for key in labels + ["FE3.account.scope"]
        ],
        upload=dict(
            starts=int(live),
            steers=0,
            interrupts=0,
            files=int(not expired),
            verified=True,
            sameOperation=True,
        ),
        trace=[[n, op, status] for n, (op, value) in enumerate(wire) for status in (None, value)],
    )
    if scoped:
        report.update(beforeSelection=1, refreshes=1)
    if case.startswith("settled-"):
        report.update(foreign401=0, removals=1)
    return row, report


class UploadRecheck(unittest.TestCase):
    def test_original_expiry_uses_its_own_driver_and_any_failure_is_propagated(self):
        argv = ["upload_recheck.py", "pins", "matrix", "private", "--cases", "original-expired"]
        with patch("replay.run", return_value=1) as replay:
            with patch("sys.argv", argv + ["live-button"]), self.assertRaisesRegex(ValueError, "separately"):
                main()
            replay.assert_not_called()
            with patch("sys.argv", argv):
                self.assertEqual(main(), 1)
            self.assertEqual(
                replay.call_args.kwargs,
                {"cases": {"original-expired": "upload_receipt_pair --case expired"}},
            )

    def test_old_roster_cannot_replace_or_arrive_as_new(self):
        old = dict(request=4, status=200, held=True, manage=True, restricted=False)
        new = dict(request=5, status=200, selected=True, manage=False, restricted=False)

        def test(before, after, missing):
            return roster(
                "\n".join("# H045 " + json.dumps(group) for group in [[], [], [], [], before, after, missing])
            )

        self.assertEqual(test([old, new], [new, old], [old])["after"], [new, old])
        another = dict(new, request=7)
        self.assertEqual(test([old, another], [new, old], [old])["before"], [old, another])
        for wrong in ([new, old], [old], [old, new, new], [old, dict(new, manage=True)]):
            with self.assertRaises(ValueError):
                test(wrong, [new, old], [old])

    def test_duplicate_must_be_observed_at_http_and_rejected_before_a_second_start(self):
        mark = dict(stage="repeat", eof=False, starts=1, confirmed=1, rejected=1, total=2)
        failure = (
            "\nINT063 duplicate rejected\n3 !== 2\nself.assertEqual(rejected.strip()\nFAILED (failures=1)"
        )
        log = "INT063:" + json.dumps(mark) + failure
        self.assertTrue(receipt("duplicate", 1, log, "")["duplicateRejected"])
        for code, wrong in (
            (0, log),
            (1, log.replace("3 !== 2", "")),
            (1, "INT063:" + json.dumps(dict(mark, starts=2)) + failure),
        ):
            with self.assertRaises(ValueError):
                receipt("duplicate", code, wrong, "")

    def test_bound_and_serial_need_full_receipts(self):
        for case in CASES:
            for touch in (False, True):
                row, report = sample(case, touch)
                self.assertTrue(assess(row, report))
                report["checks"][1]["id"] = "INT.upload.bound"
                self.assertTrue(assess(row, report))
                for i in range(len(report["checks"])):
                    partial = deepcopy(report)
                    partial["checks"].pop(i)
                    self.assertFalse(assess(row, partial))
                for field, value in report["upload"].items():
                    wrong = deepcopy(report)
                    wrong["upload"][field] = not value if type(value) is bool else value + 1
                    self.assertFalse(assess(row, wrong))
                self.assertFalse(assess(dict(row, passed=False), report))
                self.assertFalse(assess(dict(row, view="desktop" if touch else "touch"), report))

    def test_serial_capability_gate_for_old_and_current_controls(self):
        # No candidate currently exercises the unset/false branches. Run the real
        # request predicate on synthetic inputs, independent of the backend type.
        script = Path(__file__).with_name("upload_recheck_pair.mjs").read_text()
        predicate = script[script.index("function ordinary(") : script.index("function allowed(")]
        subprocess.run(
            ["node", "-"],
            input=predicate
            + """
const assert = require('node:assert/strict')
const firstText = 'test'
const control = { inputVersion: 'original' }
const body = {text: firstText, expectedTurnId: null, inputVersion: control.inputVersion}
for (const serialMessages of [true, false, undefined]) {
  control.serialMessages = serialMessages
  for (const followCurrent of [true, false, null, undefined]) {
    const test = {...body, followCurrent}
    assert.equal(ordinary(test), followCurrent === (serialMessages ? true : undefined))
    for (const bad of [{inputVersion: 'stale'}, {expectedTurnId: 'busy'}, {text: ''}])
      assert.equal(ordinary({...test, ...bad}), false)
  }
}
""",
            text=True,
            check=True,
        )

    def test_scoped_refresh_cannot_take_credit_for_a_directory_read(self):
        for case in ("scoped-control", "scoped-upload"):
            row, report = sample(case)
            for wrong in (
                {"beforeSelection": 2},
                {"refreshes": 0},
                {"refreshes": True},
                {"trace": report["trace"][2:]},
            ):
                self.assertFalse(assess(row, dict(report, **wrong)))
            report["trace"][1][2] = 401
            self.assertFalse(assess(row, report))

    def test_public_fields_are_allowlisted_and_typed(self):
        _, report = sample("scoped-control")
        clean = details(report)
        report["upload"]["operation"] = "private"
        report["headers"] = ["private"]
        self.assertEqual(details(report), clean)
        self.assertNotIn("checks", clean)
        for bad in ({"verified": 1}, {"starts": -1}, {"files": True}, {"starts": "private"}):
            with self.assertRaises(ValueError):
                details(dict(report, upload=bad))
        with self.assertRaises(ValueError):
            details(dict(report, trace=[[0, "private", None]]))

    def test_repeated_or_missing_requests_are_not_receipts(self):
        for case in ("expired-control", "expired-upload", "live-button", "denied-enter"):
            row, report = sample(case)
            trace = report["trace"]
            for op in ("H096", "H101"):
                extra = [[len(trace) // 2, op, v] for v in (None, 200)]
                self.assertFalse(assess(row, dict(report, trace=trace + extra)))
            self.assertFalse(assess(row, dict(report, trace=trace[:-1])))
        read, before = sample("expired-control")
        write, after = sample("expired-upload")
        self.assertFalse(assess(read, after))
        self.assertFalse(assess(write, before))

    def test_preflight_must_start_after_the_upload_response(self):
        for case in ("live-button", "denied-enter"):
            row, report = sample(case)
            trace = report["trace"]
            trace[3], trace[4] = trace[4], trace[3]
            self.assertTrue(safe_trace(trace))
            self.assertFalse(assess(row, report))

    def test_same_url_response_identity_and_redaction(self):
        trace = [[0, "H086", None], [1, "H086", None], [1, "H086", 401], [0, "H086", 200]]
        self.assertTrue(safe_trace(trace))
        for invalid in (
            [1, "H086", 200],
            [2, "H086", 200],
            [3, "H086", None],
            [True, "H086", None],
            [2, "private text", None],
            [2, "H027", False],
            [2, "H027", None, {}],
        ):
            self.assertFalse(safe_trace(trace + [invalid]))
        self.assertFalse(safe_trace(trace[:2] + [[1, "H101", 200]]))
        row, report = sample("expired-control")
        self.assertFalse(assess(row, dict(report, trace=trace + [[2, "H027", None], [2, "H027", 200]])))

    def test_no_checkout_or_changed_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            with self.assertRaisesRegex(ValueError, "own copy"):
                install(src, ["writes-button"], "A")
            folder = src / "scripts/frontend_acceptance"
            folder.mkdir(parents=True)
            (folder / "upload_receipt_pair.mjs").write_text("new fixture")
            with self.assertRaisesRegex(ValueError, "changed XHR"):
                install(src, ["live-button"], "C")
            self.assertEqual(len(list(folder.iterdir())), 1)
            (src / ".git").mkdir()
            with self.assertRaisesRegex(ValueError, "own copy"):
                install(src, ["clients"], "C")
