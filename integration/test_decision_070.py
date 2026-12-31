"""INT-070 receipt controls. No browser, network, or live account needed."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import decision_070_results as report
from scripts.build.common import digest


def records():
    return [
        json.loads(line)
        for line in report.base.PUBLIC.with_name("decision-070.jsonl").read_bytes().splitlines()
    ]


def first():
    row = records()[0]["suites"][0]["rows"][0]
    del row["association"]
    return row


class Decision070Tests(unittest.TestCase):
    def test_receipts_bound_to_distinct_runs_and_engines(self):
        rows = records()
        matrix = json.loads(report.base.PUBLIC.read_bytes())
        self.assertEqual(len({r["attempt"] for r in rows}), len(rows))
        for item, (name, (runner, engines, views)) in zip(rows, report.PLANS.items(), strict=True):
            self.assertEqual(item["series"], name)
            self.assertEqual(item["pins"], report.base.selected("019"))
            self.assertEqual(item["batch"], matrix["batch"])
            self.assertIs(item["serviceStarted"], False)
            self.assertEqual(item["runner"], digest(Path(runner.__file__)))
            extra = runner is not report.base
            script = runner.instrument() if extra else report.base.SCRIPT.read_bytes()
            if extra:
                self.assertEqual(item["original"], digest(Path(report.base.__file__)))
            self.assertEqual(item["script"], sha256(script).hexdigest())
            expected = [[g, "upload", e, v] for e in engines for v in views for g in "AB"]
            self.assertEqual(item["inputs"], expected)
            interrupted = False
            for key, suite in zip(expected, item["suites"], strict=True):
                g, case, engine, view = key
                self.assertEqual(suite["attempt"], item["attempt"])
                self.assertEqual(item["groups"][g]["web"], matrix["groups"][g]["frontendSha256"])
                self.assertEqual(item["groups"][g]["run"], matrix["groups"][g]["run"])
                self.assertEqual([suite[k] for k in ["group", "case", "engine", "view"]], key)
                if interrupted:
                    self.assertEqual(suite["state"], "not-run")
                    self.assertEqual(suite["rows"], [])
                else:
                    interrupted = suite["state"] == "interrupted"
                count = len(suite["rows"])
                if interrupted:
                    self.assertEqual(suite["unverified"], list(runner.JOBS[count:]))
                    self.assertNotIn("exit", suite)
                else:
                    self.assertEqual(count, len(runner.JOBS))
                for row, kind in zip(suite["rows"], runner.JOBS[:count], strict=True):
                    copy = deepcopy(row)
                    del copy["association"]
                    report.exact(row, report.verify(copy, kind, engine, view, extra, runner is report.replay))
                    if extra and kind == "network":
                        self.assertEqual(
                            [entry[0] for entry in row["received"]],
                            [1, 2, 3] if engine == "webkit" else [1, 1, 2],
                        )
                if interrupted:
                    continue
                failed = not all(r["passed"] for r in suite["rows"])
                report.exact(suite["exit"], int(failed))
                self.assertEqual(suite["state"], "failed" if failed else "passed")
            if interrupted:
                self.assertEqual(item["state"], "interrupted")
            else:
                self.assertEqual(
                    item["state"], "failed" if any(s["exit"] for s in item["suites"]) else "finished"
                )

    def test_partial_needs_a_header_then_failure_on_the_same_request(self):
        row = next(r for r in records()[-1]["suites"][0]["rows"] if r["kind"] == "partial")
        seq = row.pop("association")["posts"][1]
        for code in (200, 0):
            trace = [e for e in row["trace"] if e[:2] != [seq, code]]
            with self.subTest(missing=code), self.assertRaises(ValueError):
                report.verify(row | {"trace": trace}, "partial", "chromium", "touch", True, True)

    def test_ordinals_and_disconnected_sockets_cannot_be_reassigned(self):
        rows = {r["kind"]: r for r in records()[-1]["suites"][0]["rows"]}
        for kind, sockets in (
            ("forbidden", [2, 1, 1]),
            ("forbidden", [1, 1, 3]),
            ("partial", [1, 1, 1]),
            ("network", [1, 1, 1]),
            ("network", [1, 2, 3]),
        ):
            row = deepcopy(rows[kind])
            del row["association"]
            for entry, number in zip(row["received"], sockets, strict=True):
                entry[0] = number
            with self.subTest(kind=kind, sockets=sockets), self.assertRaises(ValueError):
                report.verify(row, kind, "chromium", "touch", True, True)

    def test_login_and_scope_must_precede_a_new_selection(self):
        original = records()[-1]["suites"][0]["rows"][-1]
        del original["association"]
        for field, bad in (
            ("signed", False),
            ("anonymous", False),
            ("received", [[1, 0, 1], [1, 1, 1], [1, 1, 1]]),
            ("sends", [11, 131072, 131072, 44]),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                report.verify(original | {field: bad}, "relogin", "chromium", "touch", True, True)
        for op in ("H027", "H086"):
            row = deepcopy(original)
            seq = next(s for s, value, phase in row["trace"] if value == op and phase == "recheck")
            for event in row["trace"]:
                if event[:2] == [seq, 200]:
                    event[1] = 403
            with self.subTest(op=op), self.assertRaises(ValueError):
                report.verify(row, "relogin", "chromium", "touch", True, True)

    def test_missing_or_stale_control_cannot_qualify(self):
        for key in ("H086", "H027"):
            row = first()
            seq = next(s for s, value, _ in row["trace"] if value == key)
            for event in row["trace"]:
                if event[0] == seq and event[1] == 200:
                    event[1] = 503
            with self.subTest(key=key), self.assertRaises(ValueError):
                report.verify(row, "forbidden", "chromium", "desktop", False)
        row = first()
        row["trace"][0][-1] = "choose"
        with self.assertRaises(ValueError):
            report.verify(row, "forbidden", "chromium", "desktop", False)

    def test_extra_send_wrong_message_and_overwritten_failure_rejected(self):
        for key, value in (
            ("message", "unavailable"),
            ("draft", False),
            ("errors", 1),
            ("authorized", False),
            ("private", "unknown"),
        ):
            row = first() | {key: value}
            with self.subTest(key=key), self.assertRaises(ValueError):
                report.verify(row, "forbidden", "chromium", "desktop", False)
        row = first()
        row["trace"].append([len(row["trace"]) // 2 + 1, "H096", "reselect"])
        with self.assertRaises(ValueError):
            report.verify(row, "forbidden", "chromium", "desktop", False)
        row = records()[0]["suites"][0]["rows"][-1]
        del row["association"]
        row["passed"] = True
        with self.assertRaises(ValueError):
            report.verify(row, "network", "chromium", "desktop", False)

    def test_same_file_label_does_not_allow_old_bytes_after_reselection(self):
        row = first()
        row["wire"][2][1] = 131072
        with self.assertRaises(ValueError):
            report.verify(row, "forbidden", "chromium", "desktop", False)
        row = first()
        row["counts"][2][1] += 1
        with self.assertRaises(ValueError):
            report.verify(row, "forbidden", "chromium", "desktop", False)
