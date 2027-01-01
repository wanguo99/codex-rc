"""Offline regression checks for FE0–10 attribution. Archive edits stay in memory."""

import unittest
from unittest.mock import patch

from check_ledger import check_archive, read_rows
from fe11_baseline import BASE
from ledger_sources import BASELINE_TESTS, check_hits, locations, source, span, verify_phase
from matrix import PROGRESS, index, matrix
from pair_evidence import FINAL, SHORT
from review_ledger import pair_runs
from review_pairs import check_snapshot, verify_assertion


class SourceTests(unittest.TestCase):
    def test_terminal_erratum_does_not_repair_other_paths_or_builds(self):
        wrong = "frontend/src/workspace/TerminalPane.vue"
        build = "e61c842612df76c2132442712219abb9b4f59f35"
        update = dict(commit=build, evidence=dict(stage="FE10.3"), locations=[wrong])
        self.assertEqual(
            locations("W24-205", update), ["frontend/src/features/terminal/TerminalPane.vue:614"]
        )
        self.assertEqual(update["locations"], [wrong])
        for key, change in [
            ("W24-204", {}),
            ("W24-205", dict(commit=BASE)),
            ("W24-205", dict(evidence=dict(stage="FE10.2"))),
            ("W24-205", dict(locations=["frontend/src/another/TerminalPane.vue"])),
        ]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Missing"):
                locations(key, update | change)

    def test_ranges_belong_to_exact_tree(self):
        for ref in (
            "frontend/src/SessionRow.vue:0",
            "frontend/src/SessionRow.vue:3-1",
            "frontend/src/SessionRow.vue:1-999999999",
            "frontend/src/unknown/SessionRow.vue:1",
        ):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                span(BASE, ref)

    def test_fe0_product_assertion_and_later_probe_use_different_commits(self):
        product = "bfc1b09c4f9393f3b209b6101c4226cdcf0cc48b"
        path = "frontend/tests/tab-sessions.mjs"
        check_hits(product, "W01-016", "V5388", path, [106], True)
        with self.assertRaisesRegex(ValueError, "Missing assertion"):
            check_hits(BASELINE_TESTS, "W01-016", "V5388", path, [106], True)
        probe = "scripts/frontend_acceptance/condition-probes.mjs"
        check_hits(product, "W01-025", "result", probe, [17], True)
        with self.assertRaisesRegex(ValueError, "Wrong check ID"):
            check_hits(product, "W01-024", "result", probe, [17], True)

    def test_wait_requires_its_historical_rewrite(self):
        path = "docs/web-feature-inventory/tests/planning-mode.test.mjs"
        check_hits(BASELINE_TESTS, "W19-349", "replacement:V1622", path, [223], True)
        with self.assertRaisesRegex(ValueError, "Missing assertion"):
            check_hits(BASELINE_TESTS, "W19-349", "V1622", path, [223], True)
        with patch("ledger_sources.source", side_effect=[source(BASELINE_TESTS, path), []]):
            with self.assertRaisesRegex(ValueError, "Missing replacement"):
                check_hits(BASELINE_TESTS, "W19-349", "replacement:V1622", path, [223], True)

    def test_phase_rejects_an_out_of_bounds_hit_and_a_wait(self):
        path = PROGRESS.with_name("frontend-fe6.jsonl")
        rows = read_rows(path)
        case = next(r for r in rows if r.get("id") == "W15-191")
        first = next(iter(case["checks"]["V6679"].values()))
        numbers = first["frontend/tests/workspace/prompt-library.mjs"]
        self.assertEqual(numbers, [80])
        definitions = index(matrix())
        progress = index(read_rows(PROGRESS))
        for line, reason in [
            (999999999, "Bad assertion line"),
            (78, "Missing assertion"),
            (79, "Missing assertion"),
            (69, "Changed run"),
        ]:
            numbers[:] = [line]
            with self.subTest(line=line), patch("check_ledger.read_rows", return_value=rows):
                with self.assertRaisesRegex(ValueError, reason):
                    check_archive("FE6", path, definitions, progress)

    def test_a_service_method_does_not_substitute_for_its_neighbor(self):
        path = PROGRESS.with_name("frontend-fe2.jsonl")
        rows = read_rows(path)
        case = next(row for row in rows if row.get("id") == "Y774")
        case["source"] = "tests/test_web_accounts.py:799"
        with self.assertRaisesRegex(ValueError, "Wrong service case Y774"):
            verify_phase(path, rows)

    def test_swapping_two_real_multiline_calls_does_not_swap_ownership(self):
        snap, first, *_ = read_rows(FINAL)
        a, b = first["variants"][0]["reports"][0]["checks"][:2]
        path = "scripts/frontend_acceptance/account_pair.mjs"
        files = {path: source(snap["testCommit"], path)}
        self.assertEqual([a["id"], b["id"]], ["W03-078", "W03-107"])
        verify_assertion(a, files)
        verify_assertion(b, files)
        a["check"], b["check"] = b["check"], a["check"]
        for check in [a, b]:
            with self.assertRaisesRegex(ValueError, "Wrong check ID"):
                verify_assertion(check, files)

    def test_comment_or_other_static_id_is_not_a_hit(self):
        path = "scripts/frontend_acceptance/example.mjs"
        check = dict(id="W03-078", check=path + ":1")
        for line in (
            "// check('W03-078', true)",
            "else check('W03-107', true)",
            'self.check("W03-107", True)',
        ):
            with self.subTest(line=line), self.assertRaises(ValueError):
                verify_assertion(check, {path: [line]})

    def test_both_labels_exist_at_this_call_but_only_one_was_recorded(self):
        snap, *rows = read_rows(SHORT)
        check = next(
            c
            for row in rows
            for variant in row["variants"]
            for report in variant["reports"]
            for c in report.get("checks", [])
            if c["id"] == "W24-470"
        )
        self.assertEqual(check["check"], "scripts/frontend_acceptance/panels_pair.mjs:143")
        check_snapshot(snap, "FE10.3", SHORT, rows)
        check["id"] = "W24-471"
        with self.assertRaisesRegex(ValueError, "Changed run"):
            check_snapshot(snap, "FE10.3", SHORT, rows)

    def test_service_and_browser_do_not_transfer_between_builds(self):
        snapshots = dict(a=dict(commit="first", testCommit="ta"), b=dict(commit="second", testCommit="tb"))
        refs = dict(python={"a:2": ["webkit"]}, rust={"b:3": ["chromium"]})
        self.assertEqual(
            list(pair_runs(refs, snapshots)),
            [
                dict(reference="a:2", commit="first", testCommit="ta", service="python", engines=["webkit"]),
                dict(reference="b:3", commit="second", testCommit="tb", service="rust", engines=["chromium"]),
            ],
        )


if __name__ == "__main__":
    unittest.main()
