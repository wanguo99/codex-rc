"""Offline checks for the paired regression ledger. No services or browsers required."""

import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from pair_evidence import ENGINES, PAIR_ARCHIVES, Scenario, matches, resources, summarize, variants, w_ids
from review_pairs import pair_index, verify_assertion, verify_browser_links, verify_pairs, verify_prerequisite
from run_pairs import command, select


def observation(item="W18-712", input_mode="touch"):
    return {
        "checks": [
            {
                "id": item,
                "check": "scripts/frontend_acceptance/interaction_access_pair.mjs:115",
                "scope": "消息撤下",
                "viewport": {"width": 390, "height": 844},
                "input": input_mode,
            }
        ],
        "limits": ["合成"],
    }


class PairTests(unittest.TestCase):
    def test_independent_ui_branches_keep_their_own_test_snapshot(self):
        snapshot = dict(commit="product", testCommit="ui", stage="FE10.7")
        paired = dict(snapshot, testCommit="service")
        key = "W04-006"
        refs = {key: ["ui:2", "ui:3"]}
        evidence = dict(
            stage="FE10.7", previous="original", boundaries=refs[key], testCommit="ui", references=refs[key]
        )
        old = dict(evidence=dict(references=["original"]))
        progress = {key: dict(updates=[old, dict(commit="product", evidence=evidence)])}

        def verify():
            return verify_browser_links(snapshot, paired, refs, progress, "boundaries")

        self.assertEqual(verify(), refs)
        evidence["references"] = ["pair:2"]
        with self.assertRaisesRegex(ValueError, key):
            verify()
        evidence.update(observed={"python": ["webkit"]}, testCommit="service")
        self.assertEqual(verify(), refs)
        evidence["boundaries"] = ["ui:2"]
        with self.assertRaisesRegex(ValueError, key):
            verify()
        paired["commit"] = "other"
        with self.assertRaisesRegex(ValueError, "builds differ"):
            verify()

    def test_search_focus_cannot_stand_in_for_layout_or_a_rust_gate(self):
        python = Scenario("find_quota_pair", "python", ("--narrow",))
        rust = Scenario("find_quota_pair", "rust", ("--narrow",))
        real = ["W12-278.late-quota", "FE10.quota.layout", "FE3.account.scope"]
        stub = ["W12-278.quota-blocked", "FE3.account.scope"]

        def observed(case, keys):
            return w_ids(case, "webkit", [{"checks": [{"id": key} for key in keys]}])

        self.assertEqual(observed(python, real), {"W12-278"})
        self.assertEqual(observed(rust, stub), {"W12-278"})
        desktop = Scenario("find_quota_pair", "python")
        for case, keys in (
            (python, [real[0], real[-1]]),
            (desktop, real),
            (python, stub),
            (rust, real),
        ):
            with self.assertRaisesRegex(ValueError, "quota gate"):
                observed(case, keys)

    def test_separate_stages_cannot_share_an_archive(self):
        with self.assertRaisesRegex(ValueError, "Missing paired build"):
            verify_pairs(dict.fromkeys(PAIR_ARCHIVES), {}, "FE10.3")

    def test_prerequisite_must_reference_the_exact_rust_boundary(self):
        path = PAIR_ARCHIVES[0]
        variants = [{"reports": [observation("H039.blocked")]}]
        archives = {
            path: [{}, {"backend": "rust", "variants": variants}, {"backend": "python", "variants": variants}]
        }
        direct = {"python": {}}
        item = {"reference": f"{path.name}:2", "id": "H039.blocked", "scope": "消息撤下"}
        verify_prerequisite(archives, direct, item)
        for key, value in (
            ("reference", f"{path.name}:1"),
            ("reference", f"{path.name}:3"),
            ("reference", "missing:2"),
            ("id", "H039"),
            ("scope", "未观察到"),
        ):
            with self.assertRaises(ValueError):
                verify_prerequisite(archives, direct, {**item, key: value})
        with self.assertRaises(ValueError):
            verify_prerequisite(archives, {**direct, "rust": {}}, item)

    def test_parallel_operations_need_both_explicit_checks(self):
        case = Scenario("receipt_parallel_pair", "python", ("--case", "same"))
        report = {
            "checks": [
                {"id": name}
                for name in (
                    "FE6.parallel.probe",
                    "FE6.parallel.auto",
                    "FE6.parallel.cancel",
                    "FE3.account.scope",
                )
            ]
        }
        self.assertEqual(w_ids(case, "chromium", [report]), {"W21-102", "W21-159"})
        for i in (1, 2):
            with self.assertRaises(ValueError):
                w_ids(case, "chromium", [{"checks": report["checks"][:i] + report["checks"][i + 1 :]}])

    def test_latest_build_keeps_older_observations_without_duplicating_the_update(self):
        key = "W15-106"
        archives = {}
        refs = []
        for n, path in enumerate(PAIR_ARCHIVES):
            archives[path] = [
                {
                    "assets": {"manifestSha256": str(n)},
                    "engines": dict.fromkeys(ENGINES, "1"),
                    "commit": str(n),
                    "testCommit": "review",
                },
                {"record": "pair"},
            ]
            refs.extend([f"{path.name}:2", f"{path.name}:3"])

        def both(snapshot, rows, files, path):
            return {
                key: {
                    s: {f"{path.name}:{line}": list(ENGINES)} for line, s in enumerate(("python", "rust"), 2)
                }
            }

        old = {"evidence": {"stage": "FE6", "references": ["prior"]}}
        item = {
            "commit": "0",
            "evidence": {
                "stage": "FE10.2",
                "testCommit": "review",
                "previous": "prior",
                "references": refs,
                "observed": {s: list(ENGINES) for s in ("python", "rust")},
            },
        }
        with (
            patch("review_pairs.check_snapshot"),
            patch("review_pairs.sources"),
            patch("review_pairs.pair_index", side_effect=both),
        ):
            result = verify_pairs(archives, {key: {"updates": [old, item]}})
            self.assertEqual(list(result[key]["rust"]), refs[1::2])
            for updates in ([], [item], [old, item, item], [old, dict(item, commit="1")]):
                with self.assertRaises(ValueError):
                    verify_pairs(archives, {key: {"updates": updates}})
            wrong_engines = dict(item, evidence={**item["evidence"], "observed": {"python": ["webkit"]}})
            with self.assertRaises(ValueError):
                verify_pairs(archives, {key: {"updates": [old, wrong_engines]}})
            item["evidence"]["references"] = refs[1:]
            with self.assertRaises(ValueError):
                verify_pairs(archives, {key: {"updates": [old, item]}})

    def test_recorded_assertion_not_just_a_filename(self):
        check = observation()["checks"][0]
        path = check["check"].rsplit(":", 1)[0]
        lines = [""] * 114
        for source in ([], lines, [*lines, "await wait()"]):
            with self.assertRaises(ValueError):
                verify_assertion(check, {path: source})
        verify_assertion(check, {path: [*lines, "check("]})

    def test_shared_fixture_does_not_imply_shared_coverage(self):
        snapshot = {
            "engines": dict.fromkeys(ENGINES, "1"),
            "assets": dict(publicFiles=1, compressedFiles={}, manifestSha256="a", compressedSha256="b"),
            "summary": {
                backend: dict(scenarios=1, runs=3, checks=3, w=int(backend == "python"))
                for backend in ("python", "rust")
            },
        }
        records = [
            dict(
                record="pair",
                entry="runtime_pair",
                id=f"runtime_pair-{backend}",
                backend=backend,
                args=[],
                variants=[dict(engines=list(ENGINES), reports=[observation(check)])],
            )
            for backend, check in (("python", "W18-712"), ("rust", "FE7.unavailable"))
        ]
        sources = {
            "scripts/frontend_acceptance/runtime_pair.py": [],
            "scripts/frontend_acceptance/interaction_access_pair.mjs": [""] * 114 + ["check("],
        }
        self.assertEqual(
            pair_index(snapshot, records, sources),
            {"W18-712": {"python": {"frontend-fe10-2.jsonl:2": list(ENGINES)}}},
        )
        query = dict(interaction="W18-712", backend="rust", engine="firefox")
        self.assertFalse(list(select(records, **query)))
        self.assertEqual(len(list(select(records, **query, with_peer=True))), 1)
        narrow = records[1] | {"args": ["--narrow"], "id": "runtime_pair-narrow-rust"}
        self.assertFalse(list(select([records[0], narrow], **query, with_peer=True)))
        records[1]["variants"][0]["reports"] = [observation("W18-712.blocked")]
        with self.assertRaises(ValueError):
            pair_index(snapshot, records, sources)
        snapshot["summary"]["rust"]["w"] = 1
        self.assertEqual(set(pair_index(snapshot, records, sources)["W18-712"]), {"python", "rust"})

    def test_only_fixture_flags(self):
        for args in [
            ("../path", "python"),
            ("runtime_pair", "network"),
            ("runtime_pair", "python", ("--rust-binary", "foo")),
            ("runtime_pair", "python", ("--case", "../foo")),
            ("runtime_pair", "python", (), (("PATH", "other"),)),
            ("terminal_asset_pair", "python"),
            ("terminal_pair", "rust", ("--simulation",)),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                Scenario(*args)
        Scenario("terminal_pair", "python", ("--simulation", "revoked", "--narrow"))
        Scenario("terminal_status_pair", "python", ("--off",))
        Scenario("terminal_status_pair", "rust", ("--narrow",))

    def test_target_timer_uses_an_explicit_dedicated_case(self):
        setting = (("FE_H079_STRICT_ATTEMPT", "1"),)
        task = Scenario("status_deadline_pair", "python", env=setting)
        self.assertEqual(command(task, "webkit", None)[1]["FE_H079_STRICT_ATTEMPT"], "1")
        original = Scenario("status_deadline_pair", "python")
        data = [observation("W22-149")]
        self.assertEqual(w_ids(original, "webkit", data), {"W22-149"})
        with self.assertRaises(ValueError):
            w_ids(task, "webkit", data)
        data[0]["checks"].append(observation("W22-149.attempt")["checks"][0])
        self.assertEqual(w_ids(task, "webkit", data), {"W22-149"})
        with self.assertRaises(ValueError):
            w_ids(original, "webkit", data)
        with self.assertRaises(ValueError):
            Scenario("runtime_pair", "python", env=setting)

    def test_only_explicit_rust_binary(self):
        rust = Scenario("runtime_pair", "rust")
        with self.assertRaises(ValueError):
            command(rust, "chromium", None)
        with patch.dict(
            "os.environ",
            {
                "RC_TASK_SCENARIO": "other",
                "FE9_SCOPE": "other",
                "FE_H079_STRICT_ATTEMPT": "1",
                "CODEX_RC_PORT": "1",
            },
        ):
            task = Scenario("plan_restore_pair", "rust", ("--narrow",), (("FE8_RELEASE_BETWEEN", "1"),))
            argv, env = command(task, "webkit", Path(__file__))
            self.assertEqual(argv[-3:], ["--narrow", "--rust-binary", __file__])
            self.assertEqual(env["FE8_RELEASE_BETWEEN"], "1")
            self.assertEqual(env["PLAYWRIGHT_BROWSER"], "webkit")
            self.assertFalse(
                set(env) & {"RC_TASK_SCENARIO", "FE9_SCOPE", "FE_H079_STRICT_ATTEMPT", "CODEX_RC_PORT"}
            )

    def test_current_dist_and_encoded_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "index.html").write_text("html")
            with self.assertRaises(ValueError):
                resources(base)
            (base / "sw.js").write_text("worker")
            (base / "sw.js.br").write_text("encoded")
            (base / "private.txt").write_text("ignored")
            assets = resources(base)
            self.assertEqual(assets["publicFiles"], 2)
            self.assertEqual(assets["compressedFiles"], {"br": 1, "gzip": 0})
            entry = Scenario("runtime_pair", "python")
            data = dict(observation(), engine="chromium", browserVersion="1", backend="python", **assets)
            self.assertEqual(summarize(entry, "chromium", [data], assets, "1"), [observation()])
            for change in (
                {"backend": "rust"},
                {"engine": "firefox"},
                {"browserVersion": "2"},
                {"failed": "id"},
                {"boundary": {}},
                {"checks": []},
            ):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    summarize(entry, "chromium", [data | change], assets, "1")
            (base / "sw.js.br").write_text("different")
            revised = resources(base)
            self.assertEqual(assets["manifestSha256"], revised["manifestSha256"])
            with self.assertRaises(ValueError):
                summarize(entry, "chromium", [data], revised, "1")

    def test_no_missing_engine_or_duplicate_variants(self):
        row = {
            "record": "pair",
            "id": "runtime_pair-python",
            "backend": "python",
            "entry": "runtime_pair",
            "args": [],
            "variants": [{"engines": list(ENGINES), "reports": [observation("W01-001.a")]}],
        }
        self.assertEqual(len(list(select([row], interaction="W01-001"))), 3)
        self.assertEqual(len(list(select([row], engine="firefox", interaction="W01-001"))), 1)
        self.assertEqual(len(list(select([row], interaction="W01-002"))), 0)
        with self.assertRaises(ValueError):
            list(select([row, row]))
        for engines in [["chromium", "firefox"], [*ENGINES, "webkit"]]:
            row["variants"][0]["engines"] = engines
            with self.assertRaises(ValueError):
                variants(row)

    def test_compare_scope_device_multiplicity_and_anchor(self):
        a, b = observation(), observation()
        b["checks"][0]["check"] = "scripts/frontend_acceptance/interaction_access_pair.mjs:88"
        self.assertTrue(matches([a], [b]))
        b["checks"][0]["check"] = "scripts/frontend_acceptance/registry_fixture.mjs:88"
        self.assertFalse(matches([a], [b]))
        self.assertFalse(matches([a], [observation(input_mode="mouse")]))
        self.assertFalse(matches([a], [a, a]))
        self.assertFalse(matches([a], [observation("W18-712.blocked")]))

    def test_observation_deadline_is_bounded(self):
        def status(elapsed, timer):
            row = observation("W22-149")
            row["checks"][0].update(
                check="scripts/frontend_acceptance/status_deadline_pair.mjs:108",
                scope=f"单次 HTTP 计时 {timer} ms。原信号在 {elapsed} ms 撤销",
            )
            return [row]

        first = status(12000, 25000)
        self.assertTrue(matches(first, status(12001, 25000)))
        self.assertFalse(matches(first, status(12001, 12000)))
        with self.assertRaises(ValueError):
            matches(first, status(15500, 25000))

    def test_refused_order_does_not_mean_supported(self):
        case = Scenario("pair_probe", "rust")
        rows = [
            dict(
                mode="rust",
                targets=n,
                revision=0,
                peerNotification=False,
                put=422,
                beforeReopen=["PUT", "GET"],
                afterReopen=["PUT", "GET", "GET"],
                moves=[
                    dict(action=a, narrow=b, notice=True, rereads=n, status=405)
                    for a, b in [("down", False), ("up", False), ("drag", False), ("drag", True)]
                ],
            )
            for n in (1, 2)
        ]
        self.assertNotIn("W09-117", w_ids(case, "firefox", rows))
        with self.assertRaises(ValueError):
            w_ids(case, "chromium", rows)
        rows[0]["moves"][0]["rereads"] = 0
        with self.assertRaises(ValueError):
            w_ids(case, "firefox", rows)


if __name__ == "__main__":
    unittest.main()
