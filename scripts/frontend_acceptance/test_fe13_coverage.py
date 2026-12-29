"""Counterexamples for FE13 raw browser attribution and replay joins."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe11_browser import bases
from fe13_coverage import (
    by_scope,
    classify,
    compact,
    delta_sites,
    exclusive_routes,
    observed_http,
    proof,
    run_directories,
)
from fe13_coverage_runs import fingerprint, inspect_run, link_replays, selection
from run_browser import digest, log_digests


class BatchCase(unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.run = self.lab / ".local/fe-domain-abc"
        self.run.mkdir(parents=True)

    def test_names_printed_by_runner_and_full_paths(self):
        other = self.run.with_name("fe-history-abc")
        other.mkdir()
        manifest = self.lab / "batch.txt"
        manifest.write_text(".local/" + other.name + "\n\n" + str(self.run) + "\n")
        self.assertEqual(run_directories(self.lab, manifest=manifest), [self.run, other])
        self.assertEqual(run_directories(self.lab, [other.name]), [other])
        self.assertEqual(run_directories(self.lab), [self.run, other])

    def test_duplicates_external_runs_missing_entries_and_empty_lists(self):
        outside = self.lab / "fe-history-abc"
        outside.mkdir()
        link = self.run.with_name(outside.name)
        link.symlink_to(outside, target_is_directory=True)
        for names in (
            [],
            [self.run.name, self.run],
            [outside],
            [link.name],
            ["../" + self.run.name],
            ["fe-missing"],
        ):
            with self.assertRaises(ValueError):
                run_directories(self.lab, names)

    def test_incomplete_declared_history_cannot_be_promoted_to_a_full_registry(self):
        folder = self.run / "tests"
        folder.mkdir()
        for n in ("a", "b"):
            (folder / f"{n}.test.mjs").touch()
        meta = dict(suite="history", jobs=1, owner=None, priority=False, match="a.test", files=["a.test.mjs"])
        self.assertEqual(selection(self.run, meta, []), (["a.test.mjs"], True))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            selection(self.run, dict(meta, match=None), [])


class RawRun(unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.run = self.lab / ".local/fe-domain-sample"
        frontend = self.run / "run/frontend"
        for path in (
            frontend / "src",
            frontend / "dist",
            self.run / "tools",
            self.run / "tests",
            self.lab / "docs",
            self.run / "original/docs",
        ):
            path.mkdir(parents=True)
        for name in ("api-v2.json", "events-v2.json"):
            for d in (self.lab / "docs", self.run / "original/docs"):
                (d / name).write_text("{}")
        (frontend / "package.json").write_text(
            json.dumps({"name": "sample", "version": "1", "scripts": {"test:domain": "node --test x.mjs"}})
        )
        (frontend / "src/sample.ts").write_text("export const marker=1")
        (self.run / "assertions.jsonl").write_text('{"frontend/tests/x.mjs:4":1}\n')
        self.meta = dict(
            suite="domain",
            engine="chromium",
            node="v22.23.5",
            engineOverride=False,
            seconds=1.2,
            assertionLines=1,
            source=digest(frontend / "src"),
            assets=digest(frontend / "dist"),
            priority=False,
            owner=None,
            match=None,
            jobs=1,
            files=[],
        )
        self.inputs = dict(
            cases={},
            probes={},
            snapshot=digest(frontend),
            frontend=digest(frontend),
            tools=digest(self.run / "tools"),
            tests=digest(self.run / "tests"),
        )
        (self.run / "snapshot").write_text(self.inputs["snapshot"])
        self.enterContext(patch("fe13_coverage_runs.recipe", return_value=self.inputs))

    def record(self, status="pass", **changes):
        line = {"pass": "ok 1 - sample", "fail": "not ok 1 - sample", "skip": "ok 1 - sample # SKIP"}[status]
        text = (
            "> sample@1 test:domain\n> node --test x.mjs\n\nTAP version 13\n# Subtest: sample\n"
            f"{line}\n  ---\n  duration_ms: 5\n  ...\n1..1\n# tests 1\n# suites 0\n"
            f"# pass {int(status == 'pass')}\n# fail {int(status == 'fail')}\n"
            f"# cancelled 0\n# skipped {int(status == 'skip')}\n# todo 0\n# duration_ms 10\n"
        )
        (self.run / "output.log").write_text(text)
        meta = (
            dict(self.meta, **self.inputs, exitCode=int(status == "fail"), logs=log_digests(self.run))
            | changes
        )
        (self.run / "run.json").write_text(json.dumps(meta))

    def inspect(self):
        return inspect_run(self.lab, self.run, [], {})[0]

    def test_only_complete_green_evidence_contributes(self):
        self.record()
        self.assertTrue(self.inspect()["eligible"])
        for state, label in (("fail", "failed"), ("skip", "skipped")):
            self.record(state)
            result = self.inspect()
            self.assertFalse(result["eligible"])
            self.assertEqual(result["state"], label)
            self.assertEqual(result["exceptions"][0]["outputLine"], 6)
        self.record("fail", exitCode=0)
        with self.assertRaisesRegex(ValueError, "Exit status"):
            self.inspect()

    def test_different_candidate_or_unsafe_runner(self):
        for bad in (
            dict(node="unexpected/path"),
            dict(frontend="bad"),
            dict(engineOverride=True),
            dict(originalReviews=True),
            dict(seconds=0),
        ):
            self.record(**bad)
            with self.assertRaises(ValueError):
                self.inspect()
        self.record()
        (self.run / "run/frontend/src/sample.ts").write_text("edited")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.inspect()

    def test_red_and_green_log_hashes_are_both_checked(self):
        for state in ("pass", "fail"):
            self.record(state)
            (self.run / "output.log").write_text("truncated")
            with self.assertRaisesRegex(ValueError, "modified"):
                self.inspect()
        (self.run / "assertions.jsonl").write_text('{"frontend/tests/x.mjs:4":false}\n')
        self.record()
        with self.assertRaisesRegex(ValueError, "counter"):
            self.inspect()

    def test_replay_never_replaces_a_failure_or_switches_engine(self):
        self.record("fail")
        previous = self.inspect()
        self.record()
        latest = self.inspect()
        runs = {"original": previous, "retry": latest}
        self.assertEqual(previous["inputSha256"], latest["inputSha256"])
        link_replays(runs, [("original", "retry")])
        self.assertEqual(previous["state"], "failed")
        self.assertEqual(latest["replayOf"], "original")
        self.record(engine="webkit")
        runs["other"] = self.inspect()
        with self.assertRaisesRegex(ValueError, "different selection"):
            link_replays(runs, [("original", "other")])
        self.assertNotEqual(fingerprint(self.meta), fingerprint(dict(self.meta, match="other")))

    def test_compact_export_omits_folders_filters_and_titles(self):
        self.record("fail")
        result = self.inspect()
        result["args"] = ["private-sample"]
        payload = compact(dict(source={}, summary={}, selected=True, sha256={}, runs={self.run.name: result}))
        serialized = json.dumps(payload)
        self.assertNotIn("sample", serialized)
        self.assertNotIn(str(self.lab), serialized)
        self.assertEqual(payload["runs"][result["sha256"]]["exceptions"], [[1, "fail", 6]])


class Attribution(unittest.TestCase):
    def test_pure_node_and_mixed_suites_do_not_relabel_assertions_as_browser_results(self):
        node = "frontend/tests/http-transport.mjs:7"
        page = "frontend/tests/http-workspace.mjs:9"
        scripts = {
            Path("pure"): (
                dict(suite="domain", engine="chromium"),
                Counter({"frontend/tests/domain.mjs:4": 1}),
            ),
            Path("mixed"): (dict(suite="http", engine="webkit"), Counter({node: 1, page: 2})),
        }
        result = by_scope(scripts, {"pure": {}, "mixed": {}})
        self.assertFalse(result["chromium"])
        self.assertEqual(result["webkit"][Path("mixed")][1], {page: 2})
        self.assertEqual(result["node"][Path("mixed")][1], {node: 1})
        self.assertIn(Path("pure"), result["node"])

    def test_history_vm_ranges_and_neighboring_browser_calls_stay_separate(self):
        # The same frozen file may drive both a real page and a vm context.
        paths = {
            "system-pwa-notices.test.mjs": (132, None),
            "workspace-statements.mjs": (10, None),
            "proof-late-sync.test.mjs": (181, None),
            "system-pwa-cache.test.mjs": (84, 322),
            "system-assets.test.mjs": (213, 83),
            "refresh-visibility.test.mjs": (10, 100),
            "shared.test.mjs": (132, 29),
            "paths/paths-late-remark.test.mjs": (325, 35),
        }
        node = {f"docs/web-feature-inventory/tests/{name}:{n}" for name, (n, _) in paths.items()}
        page = {f"docs/web-feature-inventory/tests/{name}:{n}" for name, (_, n) in paths.items() if n}
        run = Path(self.enterContext(TemporaryDirectory()))
        result = by_scope(
            {run: (dict(suite="history", engine="firefox"), Counter(node | page))}, {run.name: {}}
        )
        self.assertEqual(set(result["firefox"][run][1]), page)
        self.assertEqual(set(result["node"][run][1]), node)

    def test_history_injections_follow_their_host_even_when_repeated_under_three_engines(self):
        helpers = Path(__file__).parent
        samples, runs = {}, {}
        cases = [
            ("W24-350", "early_pwa_cache", 7),
            ("W24-344", "early_pwa_cache", 157),
            # Two independent checks for the same W, one page and one Node.
            ("W22-098", "early_dispatch", 25),
            ("W22-098", "early_dispatch", 80),
        ]
        conditions = [("W24-357", 936), ("W24-348", 947)]
        sites = {}
        for key, group, line in cases:
            sites.setdefault(key, set()).add(f"scripts/frontend_acceptance/case_groups/{group}.mjs:{line}")
        for key, line in conditions:
            sites[key] = {f"scripts/frontend_acceptance/condition-probes.mjs:{line}"}
        rows = [dict(id=key, baseline=dict(references={})) for key in sites]
        for engine in ("chromium", "firefox", "webkit"):
            run = Path(self.enterContext(TemporaryDirectory()))
            (run / "tools/case_groups").mkdir(parents=True)
            for name in (
                "case-probes.mjs",
                "condition-probes.mjs",
                "case_groups/check.mjs",
                "case_groups/early_dispatch.mjs",
                "case_groups/early_pwa_cache.mjs",
            ):
                (run / "tools" / name).write_bytes((helpers / name).read_bytes())
            (run / "cases.jsonl").write_text(
                "".join(json.dumps(dict(id=k, group=g, line=n)) + "\n" for k, g, n in cases)
            )
            (run / "conditions.jsonl").write_text(
                "".join(json.dumps(dict(id=k, line=n)) + "\n" for k, n in conditions)
            )
            cache = "docs/web-feature-inventory/tests/system-pwa-cache.test.mjs"
            meta = dict(engine=engine, suite="history", cases=True, probes=True)
            samples[run] = (meta, Counter({cache + ":84": 1, cache + ":322": 1}))
            runs[run.name] = {}
        for engine, selected in by_scope(samples, runs).items():
            result = proof(rows, selected, None, (None, {}), {}, sites, set())
            direct = {key for key, entry in result.items() if entry["direct"]}
            self.assertEqual(direct, {"W24-350", "W24-357"} if engine == "node" else {"W24-344", "W24-348"})
            self.assertEqual(result["W22-098"]["review"], ["incomplete"])
            self.assertEqual(len(result["W22-098"]["hits"]["case"]), 3 if engine == "node" else 1)

    def test_shared_routes_and_generic_websockets_cannot_define_a_trigger(self):
        def row(key):
            return {"id": key, "transport": ["H01", "H02"] if key == "one" else ["H01", "H03"]}

        records = [row(k) for k in ("one", "two")]
        contracts = {"H01": ["GET /a"], "H02": ["POST /b"], "H03": ["GET /a"], "T01": ["WEBSOCKET /events"]}
        self.assertEqual(exclusive_routes(records, contracts), {"H02"})
        with TemporaryDirectory() as root:
            folder = Path(root)
            (folder / "observed.txt").write_text("POST /b\nGET /a\nWEBSOCKET /events\nunknown\n")
            self.assertEqual(
                observed_http(folder, contracts), {k: v for k, v in contracts.items() if k != "T01"}
            )

    def test_legacy_status_driver_and_shared_calls_cannot_become_direct(self):
        def row(key, refs):
            return dict(id=key, baseline=dict(verdict="已验证通过", references=refs), transport=["H09"])

        assertion = {"V1": ["断言", "x:1"]}
        rows = [row("one", assertion), row("two", assertion), row("driver", {"V2": ["驱动", "x:2"]})]
        found = {"V1": {("run", "x:1")}, "V2": {("run", "x:2")}}
        raw = {r["id"]: r for r in bases(rows, found, set(), {}, {}, {}, {}, {})}
        self.assertEqual(classify(rows[0], raw, raw, {})["level"], "间接")
        self.assertEqual(classify(rows[-1], raw, raw, {})["level"], "未测")
        self.assertEqual(classify(rows[-1], raw, raw, {"H09": {"run"}})["level"], "触发")

    def test_red_only_missing_probes_definition_changes_and_repeated_feedback(self):
        key = "W01-001"
        row = {"id": key, "baseline": {"references": {"V1": ["断言", "x:1"]}}, "transport": []}

        def evidence(observed=True, sites=None, changed=None):
            hits = {"V1": {("run", "x:1")}} if observed else {}
            return {key: next(bases([row], hits, set(), {}, {}, {}, sites or {}, changed or {}))}

        full = evidence()
        self.assertEqual(classify(row, full, full, {})["level"], "直接")
        for partial in (evidence(False), evidence(sites={key: {"missing"}}), evidence(changed={key})):
            self.assertEqual(classify(row, partial, full, {})["level"], "间接")
        self.assertIn("ineligibleHits", classify(row, evidence(False), full, {}))

    def test_missing_delta_tests_are_visible_and_cannot_match_a_candidate_position(self):
        with TemporaryDirectory() as root:
            locations = delta_sites(Path(root))
            self.assertEqual(len(locations), 44)
            sites = {v for record in locations.values() for v in record["checks"]}
            self.assertEqual(len(sites), 227)
            self.assertTrue(all(s.startswith("unmapped:") for s in sites))


if __name__ == "__main__":
    unittest.main()
