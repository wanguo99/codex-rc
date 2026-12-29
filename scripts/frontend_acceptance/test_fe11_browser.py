"""Controls for the distinction between executed result assertions and possible trigger locations."""

import json
from pathlib import Path
import tempfile
from unittest import TestCase

from fe11_browser import (
    ROOT,
    bases,
    compact,
    completed,
    green_tap,
    legacy_schedule,
    observe,
    parsed,
    reviewed_sites,
    check_selection,
    verify_commit,
)

TAP = """TAP version 13
# Subtest: completed
ok 1 - completed
1..1
# tests 1
# suites 0
# pass 1
# fail 0
# cancelled 0
# skipped 0
# todo 0
"""


def row(key, *sites):
    return {"id": key, "baseline": {"references": {v: ("断言", "") for v in sites}}}


class BrowserEvidenceTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.lab = Path(folder.name)

    def test_unknown_case_generator_cannot_choose_an_older_recipe(self):
        frontend = self.lab / "frontend"
        self.assertFalse(legacy_schedule(frontend))
        (self.lab / "fe13-source.json").write_text("{}")
        relative = "scripts/frontend_acceptance/case_assertions.py"
        generator = self.lab / relative
        generator.parent.mkdir(parents=True)
        generator.write_bytes((ROOT / relative).read_bytes())
        self.assertFalse(legacy_schedule(frontend))
        generator.write_bytes(generator.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "case generator"):
            legacy_schedule(frontend)

    def test_strict_tap_requires_real_complete_success(self):
        self.assertEqual(green_tap(TAP), 1)
        for source in (
            TAP.replace("ok 1 - completed", "ok 1 - completed # SKIP Chromium CDP"),
            TAP.replace("ok 1 - completed", "not ok 1 - completed"),
            TAP.replace("cancelled 0", "cancelled 1"),
            TAP.replace("skipped 0", "skipped 1"),
            TAP.replace("todo 0", "todo 1"),
            TAP.replace("ok 1", "ok 2"),
            TAP + TAP,
            "TAP version 13\n1..0\n# tests 0\n# pass 0\n",
        ):
            with self.subTest(text=source), self.assertRaises(ValueError):
                green_tap(source)

    def test_partial_original_and_diagnostic_labs_are_not_full_runs(self):
        for meta in ({"exitCode": 1}, {"exitCode": 0, "originalReviews": True}):
            (self.lab / "run.json").write_text(json.dumps(meta))
            with self.assertRaises(ValueError):
                observe(ROOT / "frontend", self.lab)

    def test_script_requires_all_markers_in_order(self):
        output = self.lab / "output.log"
        labels = "keyboardChoices spaceChoices panelApprovalFocus panelSummaryFocus terminalAndStatus historySearch delayedSettings unavailableHistorySearch narrowScan".split()

        def verify(names):
            output.write_text(
                "> codex-rc-web test:accessibility\n" + "".join(f"Verified {name}\n" for name in names)
            )
            return completed({"suite": "accessibility", "engine": "chromium"}, self.lab)

        self.assertEqual(verify(labels), {"markers": 9})
        for wrong in (labels[:-1], labels[::-1], labels[:1] * 9):
            with self.assertRaises(ValueError):
                verify(wrong)

    def test_calls_exclude_comments_actions_strings_and_match_whole_expected_value(self):
        source = """// assert.equal(a,b)
const text="assert.ok(true)"
await button.click()
assert.deepEqual(
  value,
  [1, 2],
)
assert.ok(a);assert.ok(b)
"""
        result = parsed(ROOT / "frontend", {"a": source, "b": source.replace("1, 2", "1, 3")})
        self.assertEqual(set(result["a"]), {"4", "8"})
        self.assertIsNone(result["a"]["8"])
        self.assertNotEqual(result["a"]["4"], result["b"]["4"])

    def test_exact_moved_sites(self):
        sites = reviewed_sites()
        prefix = "scripts/frontend_acceptance/case_groups/"
        self.assertIn(prefix + "catalog_scope.mjs:36", sites["W08-039"])
        self.assertIn(prefix + "receipt_reconcile.mjs:129", sites["W21-136"])
        self.assertNotIn(prefix + "receipt_reconcile.mjs:128", sites["W21-136"])
        self.assertEqual(sites["W12-243"], {prefix + f"timeline_sync.mjs:{n}" for n in (21, 61)})
        self.assertEqual(sites["W18-618"], {prefix + f"interaction_layout.mjs:{n}" for n in (136, 277)})

    def test_shared_expression_even_under_distinct_v_ids_is_not_unique(self):
        items = [row("a", "V1"), row("b", "V2")]
        seen = {"V1": {("suite", "shared:2")}, "V2": {("another", "shared:2")}}
        entries = list(bases(items, seen, set(), {}, {}, {}, {}, set()))
        self.assertEqual([r["review"] for r in entries], [["shared"], ["shared"]])
        entries = list(bases(items[:1], seen, {"V1"}, {}, {}, {}, {}, set()))
        self.assertEqual(entries[0]["direct"], ["replacement:V1"])

    def test_each_case_must_match_the_id_and_its_shared_assertion(self):
        def sample(case, seen, changed=()):
            return next(
                bases(
                    [row("a", "V1")], seen, set(), {"a": {("lab", case)}}, {}, {}, {"a": {"test:2"}}, changed
                )
            )

        with self.assertRaisesRegex(ValueError, "Unregistered"):
            sample("test:3", {})
        self.assertEqual(sample("test:2", {})["missing"], ["V1"])
        seen = {"V1": {("suite", "other:1")}}
        self.assertEqual(sample("test:2", seen)["direct"], ["case"])
        self.assertFalse(sample("test:2", seen, {"a"})["direct"])

    def test_incomplete_multiline_evidence_and_conflicts_stay_blocked(self):
        items = [row("a"), row("b"), row("W19-491", "V1")]
        seen = {"V1": {("lab", "new:120")}}
        delta = {"a": {"checks": ["a:1", "a:2"]}}
        extras = {"a": {("lab", "a:1")}, "b": {("lab", "b:2")}}
        records = list(bases(items, seen, set(), {}, extras, delta, {"b": {"b:2", "b:3"}}, {}))
        self.assertTrue(all(not r["direct"] for r in records))
        self.assertEqual(records[0]["missingDelta"], ["a:2"])
        self.assertEqual(records[1]["missingCases"], ["b:3"])
        self.assertEqual(records[2]["review"], ["conflict"])

    def test_compact_only_exports_direct_calls_and_preserves_retired_ids(self):
        rows = [
            dict(
                id="a", hits={"result": [("lab", "actual:7")], "V1": [("lab", "shared:4")]}, direct=["result"]
            ),
            dict(id="old", successors=["a"]),
        ]
        paths, active, retired = compact(rows)
        self.assertEqual(paths["paths"], ["actual"])
        self.assertEqual(active["checks"], [["result", "lab", 0, 7]])
        self.assertEqual(retired, rows[-1])

    def test_require_exact_commit(self):
        for value in ("", "HEAD", "abc1234", "-" * 40):
            with self.assertRaises(ValueError):
                verify_commit(self.lab, value)

    def test_selected_history_rejects_different_case_groups_and_files(self):
        directory = self.lab / "tests"
        directory.mkdir()
        (directory / "x.test.mjs").touch()
        meta = dict(files=["x.test.mjs"], suite="history", cases={"a": [1]}, probes={"a": [1]})
        with self.assertRaisesRegex(ValueError, "Unselected history assertion"):
            check_selection(meta, self.lab, {"docs/web-feature-inventory/tests/y.test.mjs:1": 1})
        (self.lab / "cases.jsonl").write_text('{"group":"catalog_scope","id":"W08-039","line":36}\n')
        with self.assertRaisesRegex(ValueError, "Unselected case group"):
            check_selection(meta, self.lab, {})

    def test_no_tap_does_not_accept_a_generic_success_marker(self):
        path = self.lab / "output.log"
        meta = dict(suite="auth-baseline", engine="firefox")
        path.write_text("> codex-rc-web test:auth-baseline\nPASS unrelated firefox\n")
        with self.assertRaisesRegex(ValueError, "Incomplete script"):
            completed(meta, self.lab)
        path.write_text(
            "> codex-rc-web test:auth-baseline\nPASS bounded identity/startup baseline and synthetic business operations: firefox\n"
        )
        self.assertEqual(completed(meta, self.lab), {"markers": 1})
