"""The browser audit records red and skipped cases without admitting them as green."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fe11_browser_audit import (
    ADDED,
    ARCHIVE,
    FOURTH,
    SIXTH,
    FIFTH,
    SECOND,
    THIRD,
    compare,
    evidence,
    fingerprint,
    FIELDS,
    observations,
    failure,
    publish,
    reference,
    registry,
    source_sites,
    tap,
    verify_titles,
)
from fe11_history_replay import ordered
from run_browser import digest, log_digests

TAP = """TAP version 13
# Subtest: approval
ok 1 - approval
  ---
  duration_ms: 2
  ...
# Subtest: touch
ok 2 - touch # SKIP unsupported
  ---
  duration_ms: 1
  ...
# Subtest: retry
not ok 3 - retry
  ---
  duration_ms: 3
  location: 'file:///lab/run/frontend/tests/workspace/demo.mjs:4:1'
  name: 'TimeoutError'
  stack: |-
    run (file:///lab/tools/case_groups/demo.mjs:9:2)
  ...
1..3
# tests 3
# suites 0
# pass 1
# fail 1
# cancelled 0
# skipped 1
# todo 0
# duration_ms 6
"""


class BrowserAudit(unittest.TestCase):
    def test_fifth_run_keeps_all_exceptions(self):
        runs = reference(FIFTH)
        self.assertEqual(len(runs), 6)
        self.assertEqual(
            [sum(s["tap"][k] for s, _ in runs.values()) for k in ("pass", "fail", "skipped")], [6374, 48, 7]
        )
        self.assertEqual(sum(len(rows) for _, rows in runs.values()), 55)
        self.assertTrue(all(s["revision"].startswith("e6015c02") for s, _ in runs.values()))

    def test_sixth_run_keeps_all_exceptions(self):
        runs = reference(SIXTH)
        self.assertEqual(len(runs), 6)
        self.assertEqual(
            [sum(s["tap"][k] for s, _ in runs.values()) for k in ("pass", "fail", "skipped")], [6392, 30, 7]
        )
        self.assertEqual(sum(len(rows) for _, rows in runs.values()), 37)
        self.assertTrue(all(s["revision"].startswith("0d716125") for s, _ in runs.values()))

    def test_fourth_run_keeps_all_exceptions(self):
        runs = reference(FOURTH)
        self.assertEqual(len(runs), 6)
        self.assertEqual(
            [sum(s["tap"][k] for s, _ in runs.values()) for k in ("pass", "fail", "skipped")], [6392, 30, 7]
        )
        self.assertEqual(sum(len(rows) for _, rows in runs.values()), 37)
        self.assertTrue(all(s["revision"].startswith("6939a5d4") for s, _ in runs.values()))

    def test_third_run_keeps_all_exceptions(self):
        runs = reference(THIRD)
        self.assertEqual(len(runs), 6)
        self.assertEqual(
            [sum(s["tap"][k] for s, _ in runs.values()) for k in ("pass", "fail", "skipped")], [6395, 27, 7]
        )
        self.assertEqual(sum(len(rows) for _, rows in runs.values()), 34)
        self.assertTrue(all(s["revision"].startswith("fc3d9bd1") for s, _ in runs.values()))

    def test_second_run_preserves_prior_outcomes(self):
        runs = reference(SECOND)
        self.assertEqual(len(runs), 6)
        self.assertEqual(
            [sum(s["tap"][k] for s, _ in runs.values()) for k in ("pass", "fail", "skipped")], [6396, 26, 7]
        )
        rows = [r for _, details in runs.values() for r in details.values()]
        self.assertEqual(sum(r["previous"] == "fail" for r in rows), 19)
        self.assertEqual(sum(r["previous"] == "pass" for r in rows), 7)
        self.assertEqual(sum(r["previous"] == "skip" for r in rows), 7)
        self.assertEqual(sum(r.get("sameStop", False) for r in rows if r["status"] == "fail"), 18)

    def test_archive_without_private_runs(self):
        runs = reference()
        self.assertEqual(len(runs), 6)
        self.assertEqual(
            [sum(s["tap"][k] for s, _ in runs.values()) for k in ("pass", "fail", "skipped")], [6373, 34, 7]
        )
        self.assertTrue(
            all(
                not Path(e["registration"]).is_absolute()
                for _, details in runs.values()
                for e in details.values()
            )
        )
        with TemporaryDirectory() as d:
            forged = Path(d) / "first.jsonl"
            forged.write_text(ARCHIVE.read_text().replace('"status":"fail"', '"status":"pass"', 1))
            with self.assertRaisesRegex(ValueError, "Changed"):
                reference(forged)

    def test_input_integrity(self):
        with TemporaryDirectory() as d:
            lab = Path(d)
            for name in ("output.log", "observed.txt", "assertions.jsonl", "conditions.jsonl"):
                (lab / name).write_text("original")
            (lab / "snapshot").write_text("abc")
            meta = dict(
                suite="workspace",
                snapshot="abc",
                probes={"check": [1]},
                cases={},
                exitCode=1,
                seconds=1,
                logs=log_digests(lab),
            )
            meta.update(
                dict.fromkeys(["tools", "tests", "frontend", "source", "assets"], digest(lab / "empty"))
            )
            (lab / "output.log").write_text("modified")
            with self.assertRaisesRegex(ValueError, "changed log"):
                evidence(lab, meta, "abc")
            (lab / "tools").mkdir()
            (lab / "tools/demo.mjs").touch()
            with self.assertRaisesRegex(ValueError, "Changed tools"):
                evidence(lab, meta, "abc")
            with self.assertRaisesRegex(ValueError, "Filtered"):
                evidence(lab, {**meta, "match": "demo.mjs"}, "abc")
            (lab / "partial.json").touch()
            with self.assertRaisesRegex(ValueError, "Partial"):
                evidence(lab, meta, "abc")

    def test_immutable_recipe_and_old_condition_locations(self):
        meta = dict.fromkeys(FIELDS, "fixture")
        self.assertEqual(fingerprint(meta), fingerprint({**meta, "seconds": 1}))
        for field in FIELDS:
            with self.subTest(field=field):
                self.assertNotEqual(fingerprint(meta), fingerprint({**meta, field: "changed"}))
        with TemporaryDirectory() as d:
            lab = Path(d)
            (lab / "tools").mkdir()
            helper = lab / "tools/condition-probes.mjs"
            helper.write_text("check('W01-025', label)\n")
            log = lab / "conditions.jsonl"
            log.write_text(json.dumps(dict(id="W01-025", line=1)))
            self.assertEqual(observations(lab, False), {"caseIds": 0, "conditionIds": 1})
            log.write_text(json.dumps(dict(id="W01-026", line=1)))
            with self.assertRaisesRegex(ValueError, "Wrong check ID"):
                observations(lab, False)

    def test_tap_results(self):
        rows, _ = tap(TAP)
        self.assertEqual([r["status"] for r in rows], ["pass", "skip", "fail"])
        self.assertEqual(rows[1]["skipReason"], "unsupported")
        self.assertEqual(
            failure(rows[2]["block"], "frontend/tests/workspace/demo.mjs:4:1"),
            {"error": "TimeoutError", "stop": "scripts/frontend_acceptance/case_groups/demo.mjs:9:2"},
        )
        with self.assertRaisesRegex(ValueError, "registration"):
            failure(rows[2]["block"], "frontend/tests/workspace/demo.mjs:3:1")

    def test_reject_tap_edits(self):
        for before, after in [
            ("not ok 3", "ok 3"),
            (" # SKIP unsupported", ""),
            ("ok 2", "ok 1"),
            ("# Subtest: retry", "# Subtest: stale"),
            ("1..3", "1..2"),
            ("# cancelled 0", "# cancelled 1"),
            ("# duration_ms 6", ""),
            ("# tests 3", "Bail out!\n# tests 3"),
            ("  duration_ms: 2", "  not ok 2 - nested"),
            ("  ...", ""),
        ]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                tap(TAP.replace(before, after, 1))

    def test_additions_cannot_replace_or_reorder_old_titles(self):
        original = ["A", "B"]
        additions = sorted(ADDED)
        self.assertEqual(len(additions), 5)
        verify_titles(["A", *additions, "B"], ordered(original), ADDED)
        for names in [
            ["B", "A", *additions],
            ["A", *additions],
            original + additions[:-1],
            original + additions + ["unexpected"],
            original + additions + ["B"],
        ]:
            with self.subTest(names=names), self.assertRaises(ValueError):
                verify_titles(names, ordered(original), ADDED)

    def test_different_stop_remains_failed(self):
        before = {"title": "A", "no": 1, "status": "fail", "group": "R20", "stop": "demo.mjs:1:1"}
        row = {**before, "no": 2, "stop": "demo.mjs:2:1"}
        compare(row, before, set())
        self.assertEqual((row["previousNo"], row["sameStop"], row["status"]), (1, False, "fail"))
        with TemporaryDirectory() as d:
            out = Path(d) / "result"
            with self.assertRaisesRegex(SystemExit, "Nonpassing"):
                publish(out, [], [row])
            self.assertEqual(json.loads((out / "changes.jsonl").read_text()), row)

    def test_skip_alone_still_blocks(self):
        with TemporaryDirectory() as d, self.assertRaisesRegex(SystemExit, "Nonpassing"):
            publish(Path(d) / "result", [], [{"status": "skip", "previous": "skip"}])

    def test_static_locations_and_single_entry(self):
        with TemporaryDirectory() as d:
            lab = Path(d)
            meta = {"suite": "workspace", "jobs": 1, "files": []}
            (lab / "run.json").write_text(json.dumps(meta))
            front = lab / "run/frontend"
            tests = front / "tests"
            (tests / "workspace").mkdir(parents=True)
            package = {
                "name": "demo",
                "version": "1",
                "scripts": {"test:workspace:domains": "node --test tests/workspace-domains.mjs"},
            }
            (front / "package.json").write_text(json.dumps(package))
            (tests / "workspace-domains.mjs").write_text("import './workspace/demo.mjs'\n")
            (tests / "worker.mjs").write_text("test('worker', () => {})\n")
            (tests / "workspace/demo.mjs").write_text("""import '../worker.mjs'
throw Error('The locator must never evaluate the test module')
function exercise(label) { test(label, () => {}) }
exercise('mobile')
for(const i of [1,2]) test(`row ${i}`, () => {})
""")
            files, prefix = registry(lab, meta)
            self.assertEqual(files, ["workspace/demo.mjs"])
            self.assertEqual(tap("\n".join(prefix) + "\n" + TAP, prefix)[1]["skipped"], 1)
            sites = source_sites(lab, ["worker", "mobile", "row 1", "row 2"], files)
            self.assertEqual(sites[0]["source"], "frontend/tests/worker.mjs:1:1")
            self.assertEqual(sites[1]["registration"], "frontend/tests/workspace/demo.mjs:3:28")
            self.assertEqual(sites[1]["source"], "frontend/tests/workspace/demo.mjs:4:1")
            self.assertEqual(sites[2], sites[3])
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                registry(lab, {**meta, "jobs": 2})
