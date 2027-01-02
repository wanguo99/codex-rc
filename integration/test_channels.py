"""Do not turn one service's results or a partial run into a two-sided WSS finding."""

from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import channel_results as lab
from channel_results import close_status, paired_cases
from explain import ACCOUNT_NOTICE, observe_cycles, reference_notice
from explain import NOTICE_429, NOTICE_IDS, PROMPT_CASES, PROMPT_IDS, additional_observation
from paired import CLIENTS, EVENTS, summarize
from service_lab import select_engine


def pins(number):
    return lab.read_pins(lab.ROOT / f"integration/batches/{number}.json")


class ChannelBatches(unittest.TestCase):
    def test_frozen_drivers_and_original_browser_variants(self):
        original = lab.ROOT / "docs/acceptance/001"
        first = json.loads((original / "channels-C.json").read_bytes())
        self.assertEqual(len(lab.CASES), 17)
        self.assertEqual(sum(len(v.split()) for v in lab.CASES.values()), 58)
        for number in ("001", "006", "007", "010"):
            selected = pins(number)
            lab.review(lab.ROOT / f"docs/acceptance/{number}", selected)
            for name, (file, _) in lab.CHANNELS.items():
                source = lab.git(lab.ROOT, "show", selected[lab.BE] + ":scripts/" + file)
                for label, report in first["extra"].items():
                    if name in report:
                        result = select_engine(
                            name, source, label.split("-")[0], label.endswith("paste"), "close" in label
                        )
                        self.assertEqual(sha256(result).hexdigest(), report[name]["script"])
        with self.assertRaises(ValueError):
            lab.review(original, pins("007"))
        with patch.object(lab, "git", return_value=b"changed"), self.assertRaises(ValueError):
            lab.review(original, pins("001"))

    def test_same_backend_commit_does_not_authorize_another_candidate(self):
        root = lab.ROOT / "docs/acceptance"
        current = pins("010")
        self.assertEqual(lab.review(root / "010", current), "010")
        for number in ("007", "008", "009"):
            wrong = pins(number)
            self.assertEqual(current[lab.BE], wrong[lab.BE])
            with self.subTest(other=number), self.assertRaises(ValueError):
                lab.review(root / number, current)
            with self.subTest(other_pins=number), self.assertRaises(ValueError):
                lab.review(root / "010", wrong)

    def test_cannot_reuse_earlier_captures_even_with_same_binary(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            freeze = root / ".local/matrix/freeze.json"
            freeze.parent.mkdir(parents=True)
            freeze.write_text("{}")
            run = root / "first"
            captures = run / "captures"
            captures.mkdir(parents=True)
            (run / "result.log").touch()
            original = captures / "live_scope.log"
            original.touch()
            lab.fresh_copies(root, [run])
            with self.assertRaisesRegex(ValueError, "Repeated"):
                lab.fresh_copies(root, [run, run])
            linked = root / "alias"
            linked.symlink_to(run)
            with self.assertRaisesRegex(ValueError, "Linked"):
                lab.fresh_copies(root, [linked])
            os.utime(original, ns=(1, 1))
            with self.assertRaisesRegex(ValueError, "pre-freeze"):
                lab.fresh_copies(root, [run])

    def test_candidate_needs_native_retry_before_any_alternative_input(self):
        first = {"terminal_browser": {"exit": 1}, "workspace_presence": {"exit": 0}}
        good = {k: {"exit": 0} for k in first}
        data = {"firefox": first, "webkit": good, "firefox-synthetic-paste": good}
        lab.check_engines(data, True, False)
        for engines, ff, wk in (
            (data, False, False),
            (data, True, True),
            ({"firefox": first}, True, False),
            (dict(data, webkit=first), True, False),
        ):
            with self.assertRaises(ValueError):
                lab.check_engines(engines, ff, wk)

    def test_candidate_service_requires_original_split_and_unmodified_retries(self):
        selected = pins("010")
        a = SimpleNamespace(
            group="C",
            logs=[Path(k) / "captures" for k in ("first", "socket", "containers", "remaining")],
            repeat_logs=[Path(k) / "captures" for k in ("late", "package_info")],
            adapted_logs=[Path("adapted/captures")],
        )
        proof = dict(binarySha256="0" * 64)
        ids = lab.routes(selected)
        suites = lab.suite_names(selected)
        fixtures, ledger = {}, []
        for mode, paths in (("initial", a.logs), ("repeat", a.repeat_logs), ("adapted", a.adapted_logs)):
            for path in paths:
                label = path.parent.name
                if mode == "initial":
                    names = lab.selection(selected, label, None, False)
                else:
                    names = ["package_info" if mode == "adapted" else label]
                failures = {"initial": {"late", "package_info"}, "repeat": {"package_info"}, "adapted": set()}
                rows = {n: {"exit": int(n in failures[mode])} for n in names}
                facts = {n: [] for n in names if not rows[n]["exit"]}
                fixtures[path] = (rows, facts)
                ledger.append((mode, rows, facts))
        receipt = dict(lab.summarize(ids, suites, ledger), excluded=["soak"])

        def collect():
            lab.candidate_logs(a, selected, proof, None, receipt)

        with (
            patch.object(lab, "attempt", side_effect=lambda folder, *_: fixtures[folder]),
            patch.object(lab, "package_info", return_value={}),
            patch.object(lab, "candidate_inputs"),
        ):
            collect()
            receipt["remainingFailures"] = ["late"]
            with self.assertRaisesRegex(ValueError, "ledger"):
                collect()
            receipt["remainingFailures"] = []
            a.repeat_logs.pop()
            del receipt["attempts"]["package_info"][1]
            with self.assertRaisesRegex(ValueError, "native service repeat"):
                collect()
            a.logs.append(a.logs[0])
            with self.assertRaisesRegex(ValueError, "first service"):
                collect()

    def test_candidate_inputs_check_original_and_adjusted_packaging_separately(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            dist = root / "lab/frontend/dist"
            scripts = root / "lab/scripts"
            inventory = root / "lab" / lab.REFRESH_PROOF
            for folder in (dist, scripts, inventory.parent):
                folder.mkdir(parents=True)
            selected = pins("010")
            rev = selected[lab.BE]
            info = dict(rustCommit=rev, webCommit=selected["main"])
            inventory.write_bytes(lab.git(lab.ROOT, "show", rev + ":" + lab.REFRESH_PROOF))
            for name in ("index.html", "sw.js"):
                (dist / name).write_text("input")
            for name in (
                "rust_regression.py",
                *(n for n, _ in lab.CHANNELS.values()),
                "test_rust_package_info.py",
            ):
                (scripts / name).write_bytes(lab.git(lab.ROOT, "show", rev + ":scripts/" + name))
            proof = dict(frontendSha256=lab.manifest(dist)["sha256"])

            def check(adapted):
                lab.candidate_inputs(root / "captures", selected, proof, ["package_info"], adapted, info)

            check(False)
            file = scripts / "test_rust_package_info.py"
            file.write_bytes(lab.adapter("package_info", file.read_bytes(), info))
            check(True)
            with self.assertRaisesRegex(ValueError, "driver"):
                check(False)
            (dist / "index.html").write_text("other")
            with self.assertRaisesRegex(ValueError, "inputs"):
                check(True)

    def test_incremental_reference_never_borrows_a_build(self):
        proof = dict(frontendSha256="web", run="selected")
        with patch.object(lab, "checked_group") as check:
            result = lab.reference(None, None, pins("006"), "D", proof)
            check.assert_not_called()
            self.assertEqual(
                result, dict(reference="python-source", referenceWeb="selected", referenceWebGroup="D")
            )
            for number in ("001", "007"):
                for group, other in (("C", "A"), ("D", "B")):
                    check.return_value = None, dict(proof, run="matching")
                    result = lab.reference(None, None, pins(number), group, proof)
                    self.assertEqual(result, dict(reference=other, referenceWeb="matching"))
                    check.assert_called_with(None, None, other)
                    check.return_value = None, dict(proof, frontendSha256="different")
                    with self.assertRaises(ValueError):
                        lab.reference(None, None, pins(number), group, proof)

    def test_inventory_and_full_suite_requirement(self):
        first = lab.ROOT / "docs/acceptance/001"
        for group in "CD":
            receipt = json.loads((first / f"service-{group}.json").read_bytes())
            lab.check_service(receipt, pins("001"))
            self.assertEqual(lab.repeats(receipt, []), {})
            for number in ("006", "007"):
                selected = pins(number)
                with self.assertRaises(ValueError):
                    lab.check_service(receipt, selected)
                current = dict(receipt, inventory=selected["main"])
                lab.check_service(current, selected)
                with self.assertRaises(ValueError):
                    lab.check_service(dict(current, attempted=17), selected)
                with self.assertRaises(ValueError):
                    lab.check_service(dict(current, initialFailures=["live_scope"]), selected)

    def test_initial_setup_interruption_stays_separate_from_later_success(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "live_scope.log"
            path.write_text("setup interrupted\n")
            first = dict(log=lab.digest(path), exit=1, mode="initial")
            failed = lab.transcript("live_scope", path, first)
            self.assertEqual(failed["beforeFailure"], {"Python": [], "Rust": []})
            self.assertEqual(failed["lastStarted"], [])
            self.assertNotIn("cases", failed)
            text = "Python scope\nPASS scope\nPython pending\nPASS pending\nPython abrupt\nPASS abrupt\n"
            path.write_text(text + text.replace("Python", "Rust"))
            later = dict(log=lab.digest(path), exit=0, mode="repeat")
            suite = dict(attempts={name: [first] for name in lab.CASES})
            suite["attempts"]["live_scope"] = [first, later]
            retry = lab.repeats(suite, [path.parent])
            self.assertEqual(retry["live_scope"][0]["cases"], ["abrupt", "pending", "scope"])
            self.assertEqual(failed["exit"], 1)
            with self.assertRaises(ValueError):
                lab.transcript("live_scope", path, first)
            with self.assertRaises(ValueError):
                lab.repeats(suite, [])
            later["mode"] = "adapted"
            with self.assertRaises(ValueError):
                lab.repeats(suite, [path.parent])

    def test_browser_capture_needs_current_catalog_and_distinct_closure_evidence(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            selected = pins("007")
            revision = selected[lab.BE]
            name = "terminal_browser"
            js = lab.CHANNELS[name][0]
            py = f"test_rust_{name}.py"
            dist = root / "lab/frontend/dist"
            capture = root / "captures"
            scripts = root / "lab/scripts"
            refresh = root / "lab" / lab.REFRESH_PROOF
            for folder in (dist, capture, scripts, refresh.parent):
                folder.mkdir(parents=True)
            for file in ("index.html", "sw.js"):
                (dist / file).write_text("test")
            proof = dict(binarySha256="a" * 64, frontendSha256=lab.manifest(dist)["sha256"])
            refresh.write_bytes(lab.git(lab.ROOT, "show", revision + ":" + lab.REFRESH_PROOF))
            (scripts / py).write_bytes(lab.git(lab.ROOT, "show", revision + ":scripts/" + py))
            original = lab.git(lab.ROOT, "show", revision + ":scripts/" + js)
            (scripts / js).write_bytes(select_engine(name, original, "webkit", observe_close=True))
            (root / "result.log").write_text(
                f"Candidate {proof['binarySha256']}\n1/1 {name} exit=0 seconds=1.0\n"
            )
            lines = []
            for side in ("Python", "Rust"):
                for case in lab.CASES[name].split():
                    lines.append(f"{side} {case}")
                    if case == "replacement":
                        lines.append("INT replacement " + ("1 0 1" if side == "Python" else "0 1 1"))
                    lines.append(f"PASS {side} {case}")
            (capture / f"{name}.log").write_text("\n".join(lines))
            record = dict(
                format="rust-contract-v1", script=py, observations=[], binarySha256=proof["binarySha256"]
            )
            target = capture / f"{name}.json"

            def collect():
                return lab.extra(root, "webkit", False, selected, proof, set(), trace=True)[name]

            target.write_text(json.dumps(dict(record, inventory=lab.service_catalog(pins("001")))))
            with self.assertRaisesRegex(ValueError, "Capture"):
                collect()
            target.write_text(json.dumps(dict(record, inventory=selected["main"])))
            result = collect()
            self.assertEqual(result["cases"], sorted(lab.CASES[name].split()))
            self.assertTrue(result["closeStatus"]["Python"]["clean"])
            self.assertEqual(result["closeStatus"]["Rust"], dict(clean=False, errors=1, closed=True))
            refresh.write_text("different")
            with self.assertRaisesRegex(ValueError, "inventory"):
                collect()


class Channels(unittest.TestCase):
    def test_error_after_replacement_never_counts_as_clean_close(self):
        p = "Python replacement\nINT replacement 1 0 1\nPASS Python replacement\n"
        r = "Rust replacement\nINT replacement 0 1 1\nPASS Rust replacement\n"
        self.assertEqual(close_status(p + r)["Rust"], dict(clean=False, errors=1, closed=True))
        for raw in (
            p,
            r,
            p + p + r,
            p + r.replace("0 1 1", "1 1 1"),
            p + r.replace("0 1 1", "0 1 0"),
            r + p.splitlines()[1],
        ):
            with self.assertRaises(ValueError):
                close_status(raw)

    def test_one_side_can_never_prove_both(self):
        py = "Python reconnect\nPASS Python reconnect\n"
        rs = py.replace("Python", "Rust")
        self.assertEqual(paired_cases("live_reconnect", py + rs), ["reconnect"])
        for wrong in (
            py,
            rs,
            py + py,
            rs + rs,
            py + rs.replace("PASS Rust", "PASS Python"),
            py + "PASS Rust reconnect",
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                paired_cases("live_reconnect", wrong)
        self.assertEqual(
            paired_cases("live_reconnect", py + "Rust reconnect", interrupted=True),
            dict(beforeFailure={"Python": ["reconnect"], "Rust": []}, lastStarted=["Rust", "reconnect"]),
        )

    def test_short_labels_also_require_distinct_service_starts(self):
        py = "Python scope\nPASS scope\nPython pending\nPASS pending\nPython abrupt\nPASS abrupt\n"
        self.assertEqual(len(paired_cases("live_scope", py + py.replace("Python", "Rust"))), 3)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            paired_cases("live_scope", py + py)

    def test_browser_must_validate_frame_and_native_sequence(self):
        checks = CLIENTS | EVENTS

        def report(names):
            return summarize(
                dict(engine="chromium", backend="rust", publicFiles=4, checks=[dict(id=k) for k in names]),
                0,
                "chromium",
                "C",
                "events",
                4,
            )["passed"]

        self.assertTrue(report(checks))
        for missing in checks:
            self.assertFalse(report(checks - {missing}))

    def test_original_notice_checks_cannot_replace_current_or_incomplete_runs(self):
        for scenario, (_, _, ids) in ACCOUNT_NOTICE.items():

            def valid(group, checks):
                return summarize(
                    dict(
                        engine="webkit", backend="python", publicFiles=4, checks=[dict(id=k) for k in checks]
                    ),
                    0,
                    "webkit",
                    group,
                    scenario,
                    4,
                )["passed"]

            self.assertTrue(valid("A", ids))
            self.assertFalse(valid("B", ids))
            for missing in ids:
                self.assertFalse(valid("A", ids - {missing}))
            with self.assertRaisesRegex(ValueError, "separately"):
                reference_notice(Path(), ["clients", scenario], "D")
            with self.assertRaisesRegex(ValueError, "separately"):
                reference_notice(Path(), ["clients", scenario, "registry-deadline"], "A")

    def test_recovery_and_prompt_edits_need_the_specific_observations(self):
        def accepted(scenario, ids):
            return summarize(
                dict(engine="webkit", backend="python", publicFiles=4, checks=[dict(id=k) for k in ids]),
                0,
                "webkit",
                "B",
                scenario,
                4,
            )["passed"]

        for case in (NOTICE_429, *PROMPT_CASES):
            keys = list(NOTICE_IDS) if case == NOTICE_429 else list(PROMPT_IDS) + ["FE3.account.scope"] * 2
            if case in ("prompt-initial", "prompt-server"):
                keys.extend(["INT.prompt.first.1", "INT.prompt.first.2"])
            with self.subTest(case):
                self.assertTrue(accepted(case, keys))
                for i in range(len(keys)):
                    self.assertFalse(accepted(case, keys[:i] + keys[i + 1 :]))
                if case in PROMPT_CASES:
                    self.assertFalse(accepted(case, keys + ["INT.prompt.lost.1"]))
                with self.assertRaisesRegex(ValueError, "Separate"):
                    additional_observation(Path(), ["clients", case, "events"])
                with self.assertRaisesRegex(ValueError, "Separate"):
                    additional_observation(Path(), [case])
        with self.assertRaisesRegex(ValueError, "Separate"):
            additional_observation(Path(), ["clients", *PROMPT_CASES])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "scripts/frontend_acceptance/fe13_prompt_pair.mjs"
            path.parent.mkdir(parents=True)
            path.write_text("new source")
            with self.assertRaisesRegex(ValueError, "Review"):
                additional_observation(Path(tmp), ["clients", "prompt-initial"])

    def test_unsupported_js_and_mixed_experiments_are_rejected(self):
        for engine in ("chromium", "firefox", "webkit"):
            with self.assertRaisesRegex(ValueError, "Review"):
                select_engine("terminal_browser", b"chromium", engine)
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "separate"):
                observe_cycles(Path(tmp), ["clients", "trace-activity-history", "activity-history"])
            path = Path(tmp) / "scripts/frontend_acceptance/activity_history_pair.mjs"
            path.parent.mkdir(parents=True)
            path.write_text("different implementation")
            with self.assertRaisesRegex(ValueError, "Review"):
                observe_cycles(Path(tmp), ["clients", "trace-activity-history"])


if __name__ == "__main__":
    unittest.main()
