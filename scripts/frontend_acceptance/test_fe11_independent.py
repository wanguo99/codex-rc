"""Adversarial fixtures for the independent feature review."""

import ast
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fe11_independent import (
    GROUPS,
    SYNC,
    MINIMUM,
    assertion_lines,
    group_sites,
    observation_batches,
    probe_summary,
    python_log,
    service_sites,
    sync_sites,
    web_hits,
)


class IndependentEvidenceTests(unittest.TestCase):
    def test_python_name_status_and_footer_must_agree(self):
        a = "test_one (test_a.Demo.test_one) ... Executing task\nok\n"
        b = "test_two (test_b.Demo.test_two)\na docstring ... skipped 'private live host'\n"
        footer = "\n" + "-" * 70 + "\nRan 2 tests in 0.1s\n\nOK (skipped=1)\n"
        self.assertEqual(
            python_log(a + b + footer, 2, 1), {"test_a.Demo.test_one": True, "test_b.Demo.test_two": False}
        )
        for raw in [
            a + b,
            a + a + footer,
            a + b.replace("test_two)", "test_one)") + footer,
            a.replace("ok", "FAIL") + b + footer,
            a + b.replace("skipped", "ok") + footer,
        ]:
            with self.assertRaises(ValueError):
                python_log(raw, 2, 1)

    def test_python_assertions_follow_only_explicit_helpers(self):
        body = (
            ast.parse("""class Example:
    def test_current(self):
        self.check()
        self.assertTrue(True)
    def check(self):
        self.assertEqual(1,1)
        self.check()
    def test_unrelated(self):
        self.assertEqual(0,1)
""")
            .body[0]
            .body
        )
        self.assertEqual(assertion_lines({m.name: m for m in body}, "test_current"), {4, 6})

    def test_observations_need_snapshot_and_unambiguous_positive_counts(self):
        stamp = {"commit": "a" * 40, "source": "b" * 64}
        header = {"record": "snapshot", "engine": "webkit", **stamp}
        suite = {
            "record": "suite",
            "id": "c" * 16,
            "sha256": "c" * 64,
            "tests": 1,
            "assertionLines": 1,
            "engine": "webkit",
            "observations": {"test.mjs:10": 1},
        }
        active = {"W01-001": {}}

        def read(change, extra=None):
            file = Mock()
            file.read_bytes.return_value = "\n".join(
                map(json.dumps, [header, {**suite, **change}, {"id": "W01-001"}])
            ).encode()
            return observation_batches([file], extra or stamp, active)

        self.assertEqual(read({})["webkit"][1]["c" * 16]["tests"], 1)
        for case in [
            {"tests": 0},
            {"engine": "firefox"},
            {"observations": None},
            {"ambiguous": ["test.mjs:10"], "assertionLines": 2},
            *({"observations": {"test.mjs:10": n}} for n in (0, True, -3)),
        ]:
            with self.assertRaises(ValueError):
                read(case)
        with self.assertRaises(ValueError):
            read({}, {"commit": "d" * 40})

    def test_loop_minimum_is_not_pooled_between_suites_or_engines(self):
        site = next(s for s, n in MINIMUM.items() if n == 21)

        def batch(n):
            return ("hash", {"session": {"observations": {site: n}}, "other": {"observations": {site: 1}}})

        result = web_hits([site], {"webkit": batch(20), "firefox": batch(21)})
        self.assertEqual(result, {"firefox": {site: [["session", 21]]}})

    def test_fewer_successful_titles_do_not_validate_probe(self):
        tap = "TAP version 13\n# Subtest: unrelated\nok 1 - unrelated\n1..1\n# tests 1\n# suites 0\n# pass 1\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        for body in (tap, tap.replace("unrelated\n1..1", "unrelated # SKIP\n1..1")):
            with self.assertRaises(ValueError):
                probe_summary("identity", body)

    def test_services_require_both_sources_and_the_exact_gap_set(self):
        keys = {"F05-016", "F11-002", "F11-006", "F11-029", "F14-002", "F21-108", "F23-022"}
        runs = {label: (Path("."), {"test": True}, {}) for label in ("A", "B")}
        with patch("fe11_independent.subprocess.check_output") as run:
            with self.assertRaisesRegex(ValueError, "Supply Python"):
                service_sites({"A": runs["A"]}, keys)
            with self.assertRaisesRegex(ValueError, "coverage"):
                service_sites(runs, keys - {"F11-006"})
            with patch("fe11_independent.python_digest", return_value="stale"):
                with self.assertRaisesRegex(ValueError, "backend"):
                    service_sites(runs, keys)
            run.assert_not_called()

    def test_service_footer_rejects_a_skip_or_wrong_test_count(self):
        raw = "test_one (__main__.Demo.test_one) ... ok\n\n" + "-" * 70 + "\nRan 1 tests in 1.0s\n\nOK\n"
        self.assertEqual(python_log(raw, 1, 0), {"__main__.Demo.test_one": True})
        for bad in (
            raw.replace("OK", "OK (skipped=1)"),
            raw.replace("1 tests", "2 tests"),
            raw.replace("... ok", "... skipped 'not ready'"),
        ):
            with self.assertRaises(ValueError):
                python_log(bad, 1, 0)

    def test_extra_build_probe_requires_the_exact_script_and_all_assertions(self):
        calls = {str(i): "hash" for i in range(17, 22)}
        with patch("fe11_independent.parsed", return_value={GROUPS: calls}) as parse:
            with (
                patch("fe11_independent.GROUPS_SHA", "0" * 64),
                self.assertRaisesRegex(ValueError, "Review group probe"),
            ):
                group_sites(Path("frontend"))
            parse.assert_not_called()
            self.assertEqual(group_sites(Path("frontend")), [f"{GROUPS}:{n}" for n in range(17, 22)])
            calls["16"] = calls.pop("17")
            with self.assertRaisesRegex(ValueError, "Review group assertions"):
                group_sites(Path("frontend"))

    def test_synchronous_editor_and_large_gzip_results_are_separate(self):
        editor, gzip = [18, 19, 20, 30, 31, 32], [46, 47, 48, 49, 52]
        calls = {str(n): "hash" for n in editor + gzip}
        with patch("fe11_independent.parsed", return_value={SYNC: calls}) as parse:
            with (
                patch("fe11_independent.SYNC_SHA", "0" * 64),
                self.assertRaisesRegex(ValueError, "Review sync probe"),
            ):
                sync_sites(Path("frontend"))
            parse.assert_not_called()
            self.assertEqual(
                sync_sites(Path("frontend")),
                {
                    "F24-138": [f"{SYNC}:{n}" for n in editor],
                    "F24-098": [f"{SYNC}:{n}" for n in gzip],
                },
            )
            calls["17"] = calls.pop("46")
            with self.assertRaisesRegex(ValueError, "Review sync assertions"):
                sync_sites(Path("frontend"))
