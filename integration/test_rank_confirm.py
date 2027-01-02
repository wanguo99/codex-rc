"""Recheck rank evidence without requiring a browser, service or private logs."""

import json
import unittest

from batch import ROOT
import rank_confirm as rank
from rank_confirm_probe import JS, PY, RUNTIME, projected, traced


def data():
    return json.loads((ROOT / "docs/acceptance/010/rank-confirm.json").read_bytes())


class Ranking(unittest.TestCase):
    def test_preserved_failures_and_separate_results(self):
        report = data()
        rank.check(report)
        trials = report["attempts"]
        self.assertEqual(set(trials), set(rank.FOLDERS))
        self.assertEqual(
            [trials[n][rank.CASE]["phase"] for n in rank.FOLDERS],
            ["held-timeout", "no-report", "complete", "complete", "socket-path", "complete"],
        )
        for key in ("001", "007", "010"):
            geometry = report["reference"][key]["geometry"]
            self.assertEqual(geometry[rank.CASE]["passed"], key != "010")
            self.assertIn(rank.FINAL, geometry["ranks-sync"]["checks"])

    def test_timeout_is_after_gesture_but_before_order_readback(self):
        code = projected()[JS].decode().splitlines()
        self.assertIn("Scoped write did not start", code[148])
        self.assertIn("11000", code[148])
        for line, part in (
            (377, "primary.allow"),
            (378, "route.fetch"),
            (379, "held.resolve(r)"),
            (387, "gesture(page, pos, true)"),
            (388, "interrupted(held.promise)"),
            (389, "title-desc"),
            (393, "pull(primary, before, finalWrite)"),
        ):
            self.assertIn(part, code[line - 1])
        self.assertEqual(data()["attempts"]["first"][rank.CASE]["row"]["checks"][-1], rank.GEOMETRY)

    def test_no_diagnostic_shortcuts(self):
        original = projected()
        changed = traced(original)
        for key in (PY, RUNTIME):
            compile(changed[key], key, "exec")
        for part in (
            "timer = setTimeout",
            "await gesture(page, pos, true)",
            "await interrupted(held.promise)",
            "await route.abort('failed')",
            "'INT.ranks.confirmed'",
            "primary.allow(route.request())",
            "await route.fetch({ maxRedirects: 0 })",
            "same(actual, refreshed)",
        ):
            self.assertGreater(original[JS].count(part.encode()), 0)
            self.assertEqual(original[JS].count(part.encode()), changed[JS].count(part.encode()))
        self.assertIn("host.verify_reads", changed[PY].decode())
        self.assertIn("process.communicate(payload), 120", changed[RUNTIME].decode())

    def test_do_not_rewrite_unknown_as_zero_or_success(self):
        for name, field, value in (
            ("first", "phase", "complete"),
            ("first", "trace", {}),
            ("repeat", "bytes", 10),
            ("repeat", "phase", "socket-path"),
            ("observed", "trace", {}),
        ):
            report = data()
            report["attempts"][name][rank.CASE][field] = value
            with self.subTest(name=name, field=field), self.assertRaises(ValueError):
                rank.check(report)
        report = data()
        report["attempts"]["first"] = report["attempts"]["isolated1"]
        with self.assertRaises(ValueError):
            rank.check(report)

    def test_unmatched_reads_and_extra_writes_are_rejected(self):
        report = data()
        steps = report["attempts"]["isolated1"][rank.CASE]["row"]["checks"]
        steps[steps.index(rank.FINAL)] = "INT.ranks.revision.1-1.2-2.2-1.3-2.0"
        with self.assertRaises(ValueError):
            rank.check(report)
        for key, unexpected in (
            ("requests", 2),
            ("allowed", False),
            ("fetchedStatus", 409),
            ("requestFailed", True),
        ):
            trace = data()["attempts"]["observed"][rank.CASE]["trace"]
            trace["control"][key] = unexpected
            with self.subTest(key=key), self.assertRaises(ValueError):
                rank.pointer_trace(trace)
        trace = data()["attempts"]["observed"][rank.CASE]["trace"]
        trace["native"][0]["writes"] = 1
        with self.assertRaises(ValueError):
            rank.pointer_trace(trace)

    def test_missing_output_does_not_identify_browser_failure(self):
        message = (
            b'File ".../runtime_pair.py", line 102, in probe\n'
            b"AssertionError: python browser produced no runtime report\n"
        )
        self.assertEqual(rank.reason("repeat", rank.CASE, b"", message), "no-report")
        with self.assertRaises(ValueError):
            rank.reason("repeat", rank.CASE, b"{}", message)
        with self.assertRaises(ValueError):
            rank.reason("repeat", rank.CASE, b"", b"OSError: AF_UNIX path too long\n")
