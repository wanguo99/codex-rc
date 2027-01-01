"""FE11 observation controls. No browser, login or server is launched."""

import json
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe11_delta_review import (
    COMPANIONS,
    design_comparisons,
    FILES,
    INDEX,
    browser_results,
    candidate_files,
    compare,
    named,
    python_sites,
    requirements,
)
from fe11_delta_run import (
    ASSETS,
    COMMIT,
    HERE,
    INVENTORY,
    FIRST_INVENTORY,
    LATEST_INVENTORY,
    SIX,
    SEVEN,
    EIGHT,
    move_root,
    OBSERVER,
    snapshot,
    SOURCE,
    entries,
    frozen_candidate,
    stamp,
    validate_entry,
)


class DeltaEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lab = Path(tmp.name)
        self.path = "probe.mjs"
        self.log = self.lab / "probe.log"
        self.hits = self.lab / "probe.jsonl"

    def launch(self, script):
        src = self.lab / self.path
        src.write_text(
            "import assert from 'node:assert/strict'\nimport test from 'node:test'\n" + script + "\n"
        )
        run = subprocess.run(
            ["node", "--import", str(OBSERVER), "--test", "--test-reporter=tap", self.path],
            cwd=self.lab,
            env=dict(os.environ, RC_FE11_HITS=str(self.hits), PLAYWRIGHT_BROWSER="chromium"),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        self.log.write_bytes(run.stdout)
        self.signature = stamp(src)
        self.row = dict(
            source=self.signature, log=stamp(self.log), hits=stamp(self.hits), exit=run.returncode
        )

    def read(self, count=1, sites=None):
        return validate_entry(
            self.lab,
            self.row,
            "chromium",
            self.path,
            sites or {"4": "body", "5": "body"},
            self.signature,
            count,
        )

    def test_only_executed_calls_in_green_tests(self):
        self.launch("test('W19-108', () => {\n if (false) assert.equal(1,2)\n assert.equal(1,1)\n})")
        self.assertEqual(self.read(), {"probe.mjs:5": 1})
        with self.assertRaises(ValueError):
            self.read(count=2)
        with self.assertRaises(ValueError):
            self.read(sites={"5": None})
        self.log.write_bytes(self.log.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            self.read()

    def test_green_title_without_calls_is_rejected(self):
        self.launch("test('W19-108 passed', () => {})")
        with self.assertRaises(ValueError):
            self.read()

    def test_a_passed_call_before_a_failure_cannot_be_used(self):
        self.launch("test('case', () => {\n assert.equal(1,1)\n assert.equal(1,2)\n})")
        self.assertNotEqual(self.row["exit"], 0)
        self.assertEqual(json.loads(self.hits.read_bytes())["observations"], {"4": 1})
        self.assertIsNone(self.read())
        self.row["exit"] = 0
        with self.assertRaises(ValueError):
            self.read()

    def test_skip_rejected_even_when_node_succeeds(self):
        self.launch("test('case', () => {\n assert.equal(1,1)\n})\ntest.skip('other',()=>{})")
        self.assertEqual(self.row["exit"], 0)
        with self.assertRaises(ValueError):
            self.read(count=2)

    def test_changed_child_metadata(self):
        self.launch("test('case', () => {\n assert.equal(1,1)\n})")
        payload = json.loads(self.hits.read_bytes())
        for change in [
            {"sha256": "0" * 64},
            {"path": "other.mjs"},
            {"engine": "webkit"},
            {"code": 1},
            {"observations": {"4": True}},
            {"observations": {"4": 0}},
        ]:
            with self.subTest(change=change):
                self.hits.write_text(json.dumps({**payload, **change}) + "\n")
                self.row["hits"] = stamp(self.hits)
                with self.assertRaises(ValueError):
                    self.read()

    def test_candidates_are_separate(self):
        self.assertEqual(FIRST_INVENTORY, "da458a803aaf7f6df15401a7d52d39b51d5a1ed5")
        self.assertEqual(SIX, "0d716125309aa5292112d7447230da03100a826d")
        self.assertEqual(snapshot(SIX)[0], FIRST_INVENTORY)
        self.assertEqual(snapshot(SEVEN)[0], LATEST_INVENTORY)
        self.assertTrue(set(snapshot(SIX)).isdisjoint(snapshot(SEVEN)))
        self.assertEqual(snapshot(EIGHT)[0], LATEST_INVENTORY)
        self.assertNotEqual(snapshot(EIGHT)[2], snapshot(SEVEN)[2])
        self.assertNotEqual(snapshot(EIGHT)[3], snapshot(SEVEN)[3])
        for bad in ["", "x" * 40, SIX[:8], SEVEN[:8], EIGHT[:8], FIRST_INVENTORY, LATEST_INVENTORY]:
            with self.subTest(commit=bad), self.assertRaises(ValueError):
                snapshot(bad)
        with self.assertRaisesRegex(ValueError, "Expected " + INVENTORY[:8]):
            frozen_candidate(self.lab)

    def test_move_requires_the_separate_earlier_tree(self):
        with patch("fe11_delta_run.COMMIT", EIGHT):
            for source in ("", str(self.lab)):
                with (
                    self.subTest(source=source),
                    patch.dict(os.environ, FE11_DELTA_MOVE_ROOT=source),
                    self.assertRaisesRegex(ValueError, "b0d28770"),
                ):
                    move_root(self.lab)
        for commit in (SIX, SEVEN):
            with patch("fe11_delta_run.COMMIT", commit):
                self.assertEqual(move_root(self.lab), self.lab)

    def test_css_is_the_only_revised_input(self):
        original = named(HERE / "fe11_delta_files.tsv", "alias", FILES)
        revised = candidate_files()
        self.assertEqual(original.keys(), revised.keys())
        self.assertEqual(
            [key for key in revised if original[key] != revised[key]], ["css"] if COMMIT != SIX else []
        )
        self.assertEqual(revised["css"]["path"], "frontend/src/workspace-ui.css")
        self.assertEqual(revised["css"]["group"], "implementation")

    def test_version_loop_and_suite_provenance(self):
        path = self.lab / "review.jsonl"
        file = "frontend/tests/workspace/new.mjs"
        files = {"probe": {"path": file, "group": "workspace"}}
        ref = file + ":4"
        header = dict(
            record="snapshot",
            engine="firefox",
            inventory=INVENTORY,
            source=SOURCE,
            assets=ASSETS,
            commit=COMMIT,
        )
        suite = dict(
            record="suite",
            suite="workspace",
            engine="firefox",
            tests=1,
            sha256="a" * 64,
            id="a" * 16,
            assertionLines=1,
            observations={ref: 1},
            logs={"output.log": "c" * 64, "assertions.jsonl": "d" * 64},
        )

        def results(h=header, s=suite):
            path.write_text("\n".join(map(json.dumps, [h, s, dict(s, sha256="b" * 64, id="b" * 16)])))
            return browser_results(path, files)

        engine, _, hits = results()
        # Two independent runs of just one branch do not cover a two-branch loop.
        row = {"checks": {"workspace": {"probe:4": 2}}}
        self.assertEqual(compare(row, files, {engine: hits})[engine]["missing"], {"probe:4": 1})
        changed = [
            {"assets": "x"},
            {"commit": "x"},
            {"source": "x"},
            {"inventory": "x"},
        ]
        for other in (SIX, SEVEN, EIGHT):
            if other == COMMIT:
                continue
            inv, _, source, assets, _ = snapshot(other)
            if inv != INVENTORY:
                changed.append({"inventory": inv})
            changed += [
                {"commit": other},
                {"assets": assets},
                {"source": source},
                {"commit": other, "inventory": inv, "assets": assets, "source": source},
            ]
        for change in changed:
            with self.subTest(change=change), self.assertRaises(ValueError):
                results(h={**header, **change})
        for change in [
            {"observations": {}},
            {"observations": {ref: True}},
            {"suite": "tasks"},
            {"engine": "webkit"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                results(s={**suite, **change})

    def test_chromium_limits_do_not_waive_other_assertions(self):
        row = {"checks": {"component": {"modes:570": 1, "modes:563": 1}, "supplement": {"ime:44": 2}}}
        got = compare(row, {"modes": {"path": "x"}, "ime": {"path": "y"}}, {})
        self.assertEqual(got["chromium"]["missing"], {"modes:570": 0, "modes:563": 0, "ime:44": 0})
        for engine in ("webkit", "firefox"):
            self.assertEqual(got[engine]["missing"], {"modes:563": 0})

    def test_separate_management_outcomes(self):
        items = named(HERE / "fe11_delta_index.tsv", "id", INDEX)
        self.assertEqual(set(COMPANIONS), {"W19-020", "W19-022"})
        self.assertTrue(items.keys().isdisjoint(COMPANIONS))
        self.assertIn(("readback", 118), requirements(COMPANIONS["W19-022"]["checks"]))
        self.assertIn(("plan", 2060), requirements(COMPANIONS["W19-020"]["checks"]))
        for key in ("F18-060", "F18-061", "W19-349", "W19-350"):
            sites = requirements(items[key]["checks"])
            self.assertEqual(sites["readback", 57], 2)
            self.assertEqual(sites["readback", 169], 6)
            self.assertEqual(sites["refresh", 207], 2)

    def test_distinct_fixtures_at_the_same_path(self):
        files = named(HERE / "fe11_delta_files.tsv", "alias", FILES)
        items = named(HERE / "fe11_delta_index.tsv", "id", INDEX)
        first, second = files["move"], files["expand"]
        self.assertEqual(first["path"], second["path"])
        self.assertNotEqual(first["sha256"], second["sha256"])
        self.assertFalse(first["overlay"])
        self.assertTrue(second["overlay"])
        self.assertIn(("move", 122), requirements(items["W18-567"]["checks"]))
        self.assertIn(("expand", 129), requirements(items["W18-566"]["checks"]))

    def test_new_sizing_design_requires_all_directions(self):
        items = named(HERE / "fe11_delta_index.tsv", "id", INDEX)
        comparison = design_comparisons()
        self.assertTrue(items.keys().isdisjoint(comparison["historicalMovement"]))
        self.assertEqual(len(comparison["historicalMovement"]), 4)
        for ident in ("F18-011", "W19-027", "W19-028"):
            current = requirements(items[ident]["checks"])
            self.assertEqual(current["stages", 264], 4)
            self.assertEqual(current["stages", 265], 4)
        self.assertIn("同意本次", items["W18-566"]["limit"])
        self.assertIn("FE11.pending.approval,FE11.pending.summary,W18-566", items["W18-566"]["serviceChecks"])

    def test_scope_and_reference_syntax(self):
        files = named(HERE / "fe11_delta_files.tsv", "alias", FILES)
        items = named(HERE / "fe11_delta_index.tsv", "id", INDEX)
        self.assertEqual(len(items), 64)
        self.assertEqual(sum(k.startswith("F") for k in items), 14)
        self.assertEqual(sum(k.startswith("W") for k in items), 50)
        for row in items.values():
            for col in ("code", "checks"):
                for alias, _ in requirements(row[col]):
                    self.assertIn(alias, files)
                    self.assertEqual(files[alias]["group"] == "implementation", col == "code")
            self.assertNotIn(".gap", row["serviceChecks"])
        additions = {
            "scripts/frontend_acceptance/fe11_approval_transition.mjs": 2,
            "scripts/frontend_acceptance/fe11_plan_return.mjs": 7,
            "scripts/frontend_acceptance/fe11_plan_unmount.mjs": 6,
        }
        for engine in ("chromium", "webkit", "firefox"):
            cases = entries(engine)
            self.assertEqual({p: cases.pop(p) for p in additions}, additions)
            self.assertEqual(sum(cases.values()), 50 if engine == "chromium" else 48)
        self.assertEqual(requirements(items["W19-035"]["checks"])["stages", 391], 2)
        self.assertEqual(requirements(items["W18-556"]["checks"])["transition", 114], 2)
        receipt = requirements(items["W19-358"]["checks"])
        self.assertEqual(receipt["journey", 76], 6)
        self.assertEqual(receipt["lifetime", 51], 6)
        self.assertIn(("journey", 229), receipt)
        for invalid in ("", "x:4,4", "x:2*0", "x:0", "x:2-20"):
            with self.assertRaises(ValueError):
                requirements(invalid)
        self.assertEqual(python_sites("report=3\nself.assertEqual(report, 3)\n"), {2})


if __name__ == "__main__":
    unittest.main()
