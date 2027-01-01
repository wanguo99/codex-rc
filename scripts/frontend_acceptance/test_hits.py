"""Negative controls for branch evidence. Runtime results are never edited."""

import json
from pathlib import Path
import tempfile
from unittest import TestCase, main
from unittest.mock import patch

from case_assertions import read_cases
from condition_assertions import strip_probe
from hits import delta_cases, read_run, relocation, source_line, verify_case_basis
from revisions import REVIEWS, replacements, revise
from run_browser import digest, log_digests, workspace_entries


class EvidenceTests(TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.lab = Path(private.name)
        self.copy = self.lab / "run/frontend/tests/example.mjs"
        self.copy.parent.mkdir(parents=True)
        (self.lab / "tests").mkdir()
        (self.lab / "tools").mkdir()
        self.copy.write_text("other\nassert.equal(a,b)\nnew\n")
        (self.lab / "assertions.jsonl").write_text('{"frontend/tests/example.mjs:2": 1}\n')
        self.record = {
            "exitCode": 0,
            "frontend": digest(self.lab / "run/frontend"),
            "source": digest(self.lab / "run/frontend/src"),
            "assets": digest(self.lab / "run/frontend/dist"),
            "tests": digest(self.lab / "tests"),
            "tools": digest(self.lab / "tools"),
            "logs": log_digests(self.lab),
            "assertionLines": 1,
        }
        self.save()

    def save(self):
        (self.lab / "run.json").write_text(json.dumps(self.record))

    def test_original_expectations_are_not_a_branch_verdict_even_if_green(self):
        self.record["originalReviews"] = True
        self.save()
        with self.assertRaisesRegex(ValueError, "diagnostic"):
            read_run(self.lab)

    def test_case_probe_preserves_all_original_assertions_or_the_complete_delta(self):
        key = "W19-003"
        delta = {key: {"checks": ["a:1", "b:2"]}}
        complete = {key: {("run", "a:1"), ("other", "b:2")}}
        verify_case_basis(key, [], {}, delta, complete)
        verify_case_basis(key, ["V1"], {"V1": {("run", "a:1")}}, {}, {})
        for baseline, observed in [
            (delta, {}),
            (delta, {key: {("run", "a:1"), ("other", "a:1")}}),
            ({}, complete),
            ({key: {"checks": []}}, complete),
        ]:
            with self.assertRaisesRegex(ValueError, "Missing shared delta"):
                verify_case_basis(key, [], {}, baseline, observed)
        with self.assertRaisesRegex(ValueError, "Missing shared assertions"):
            verify_case_basis(key, ["V1", "V2"], {"V1": {("run", "a:1")}}, delta, complete)

    def test_goal_condition_still_needs_the_result_probe(self):
        key = "W19-201"
        result = {key: {("run", "scripts/frontend_acceptance/condition-probes.mjs:373")}}
        verify_case_basis(key, [], {}, {}, result, {key})
        for missing in ({}, {key: {("run", "a:1")}}, {"W19-202": result[key]}):
            with self.assertRaisesRegex(ValueError, "Missing condition result"):
                verify_case_basis(key, [], {}, {}, missing, {key})
        with self.assertRaisesRegex(ValueError, "Missing shared delta"):
            verify_case_basis(key, [], {}, {key: {"checks": ["other:1"]}}, result, {key})

    def test_selection_registers_workspace_helpers(self):
        folder = self.copy.parent / "workspace"
        folder.mkdir()
        entry = folder / "availability.mjs"
        entry.write_text("import {\n  assertPressure,\n} from './read-pressure.mjs'\n")
        extra = folder / "unrelated.mjs"
        extra.write_text("import { other } from '../read-pressure.mjs'\n")
        for ref in ("availability", "read-pressure"):
            refs = {f"frontend/tests/workspace/{ref}.mjs"}
            self.assertEqual(workspace_entries([extra, entry], folder.parent, refs), [entry])

    def test_good_run(self):
        _, hits = read_run(self.lab)
        self.assertEqual(hits["frontend/tests/example.mjs:2"], 1)

    def test_delta_locations(self):
        self.assertEqual(len(delta_cases()), 44)

    def test_revisions_require_both_versions_and_distinct_observable_assertions(self):
        tests = self.lab / "tests"
        history = Path(__file__).resolve().parents[2] / "docs/web-feature-inventory/tests"
        seen = set()
        self.assertEqual(replacements(self.lab), {})
        for marker, name, changes, checks in REVIEWS:
            original = (history / name).read_text()
            path = tests / name
            source = self.lab / "run/frontend/src" / marker
            source.parent.mkdir(parents=True, exist_ok=True)
            source.touch()
            updated = revise(tests, path, original).splitlines()
            comparison = revise(tests, path, original, original_reviews=True).splitlines()
            self.assertEqual(len(updated), len(original.splitlines()))
            for n in changes:
                old = original.splitlines()[n - 1]
                if checks or name == "probes-usage.test.mjs":
                    self.assertEqual(comparison[n - 1], old)
                else:
                    self.assertEqual(comparison[n - 1], updated[n - 1])
            for vid, numbers in checks.items():
                self.assertNotIn(vid, seen)
                seen.add(vid)
                for n in numbers:
                    self.assertIn("assert.", updated[n - 1])
                    self.assertEqual(replacements(self.lab)[vid][n], updated[n - 1].strip())
            old = next(iter(changes.values()))[0]
            with self.assertRaisesRegex(ValueError, "outdated"):
                revise(tests, path, original.replace(old, "changed"))

    def test_runtime_coordinates(self):
        self.assertEqual(source_line({"id": "V0270", "source": "a:586", "actual": "a:587"}, 587), 586)
        with self.assertRaisesRegex(ValueError, "expanded range"):
            source_line({"id": "new", "source": "a:4-5", "actual": "a:4-6"}, 4)

    def test_modified_helper(self):
        (self.lab / "tools/example.js").write_text("throw Error()")
        with self.assertRaisesRegex(ValueError, "helper"):
            read_run(self.lab)

    def test_swapped_assertion(self):
        (self.lab / "assertions.jsonl").write_text('{"frontend/tests/example.mjs:3": 1}\n')
        with self.assertRaisesRegex(ValueError, "modified"):
            read_run(self.lab)

    def test_mode_replacement_keeps_exact_expression_and_ignores_only_registered_probe(self):
        path = "docs/web-feature-inventory/tests/refresh-plan-switch.test.mjs"
        source = "assert.ok(await toggle.isEnabled())"
        suffix = "; await detail_planning_mode.unknown(p,toggle)"
        self.assertEqual(strip_probe(path, 123, source + suffix), source)
        self.assertNotEqual(strip_probe(path, 122, source + suffix), source)
        self.assertNotEqual(strip_probe(path, 123, source + suffix + " "), source)
        self.assertNotEqual(strip_probe(path, 123, source.replace("ok", "fail") + suffix), source)

    def test_probe_anchors(self):
        path = "docs/web-feature-inventory/tests/startup.test.mjs"
        original = "工作台资源未加载"
        suffix = "; await proof.startup(page, reloadLink(page))"
        self.assertEqual(strip_probe(path, 155, original + suffix), original)
        self.assertEqual(strip_probe(path, 154, original + suffix), original + suffix)
        self.assertEqual(strip_probe(path, 155, "changed" + suffix), "changed" + suffix)

    def test_loop_observations_require_the_matching_branch_and_the_original_log(self):
        path = "docs/web-feature-inventory/tests/review/review-workspace-click.test.mjs"
        original = "assert.deepEqual(state, [0, true], mode)"
        site = original + "; await detail.propagation(ctx, mode, result)"
        self.assertEqual(strip_probe(path, 70, site), original)
        self.assertEqual(strip_probe(path, 71, site), site)
        helper = self.lab / "tools/case-probes.mjs"
        helper.write_bytes(Path(__file__).with_name(helper.name).read_bytes())
        number = next(
            n for n, s in enumerate(helper.read_text().splitlines(), 1) if "check(id, reached," in s
        )
        log = self.lab / "cases.jsonl"
        log.write_text(json.dumps(dict(id="W07-413", line=number)))
        self.record.update(
            cases={path: [70]}, suite="history", tools=digest(self.lab / "tools"), logs=log_digests(self.lab)
        )
        self.save()
        evidence = {}
        read_cases(self.lab, read_run(self.lab)[0], evidence)
        self.assertEqual(list(evidence), ["W07-413"])
        log.write_text(json.dumps(dict(id="W07-400", line=number)))
        with self.assertRaisesRegex(ValueError, "modified"):
            read_run(self.lab)
        with self.assertRaisesRegex(ValueError, "Invalid case"):
            read_cases(self.lab, self.record, {})

    def test_incomplete_or_failed(self):
        for code in (None, 1):
            self.record["exitCode"] = code
            self.save()
            with self.assertRaisesRegex(ValueError, "green"):
                read_run(self.lab)

    def test_modified_test(self):
        self.copy.write_text("throw Error()")
        with self.assertRaisesRegex(ValueError, "snapshot"):
            read_run(self.lab)

    def test_truncated_observations(self):
        (self.lab / "assertions.jsonl").write_text("")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            read_run(self.lab)

    def test_move_and_rewrite(self):
        with patch("hits.original", return_value=["assert.equal(a,b)", "old"]):
            self.assertEqual(relocation(self.lab, "frontend/tests/example.mjs", "base"), {1: 2})

    def test_duplicate_moves_need_unique_context(self):
        old = ["start", "assert.ok(x)", "end", "repeat", "assert.ok(x)"]
        self.copy.write_text("insert\nstart\nassert.ok(x)\nend\nother\nassert.ok(x)\n")
        with patch("hits.original", return_value=old):
            moves = relocation(self.lab, "frontend/tests/example.mjs", "base")
            self.assertEqual(moves[2], 3)
            self.assertNotIn(5, moves)


if __name__ == "__main__":
    main()
