"""Review public 007 evidence and the offline launch boundary without starting a service."""

from copy import deepcopy
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import migration_review as review
from migration_review import extra
import migration_review_probe as probe


class Evidence(unittest.TestCase):
    def setUp(self):
        self.pins, self.matrix = review.offline_checks.reviewed("007")

    def test_published_summary(self):
        data = review.summary()
        self.assertEqual((review.FOLDER / "migration/summary.json").read_bytes(), review.encoded(data, 2))
        self.assertEqual(
            (data["firstPassed"], data["firstCount"], data["boundaryRepeatsPassed"]), (35, 48, 5)
        )
        for group in "CD":
            self.assertEqual(data["first"][group + "-auto"]["passed"], 0)
            self.assertEqual(data["first"][group + "-restart"]["responses"], 12)
            self.assertEqual(data["triggers"][group + "-imported"]["dials"], [0, 0, 0])
            self.assertEqual(data["inheritance"][group]["preserved"]["central_push_subscriptions"], [1, 0, 1])
            self.assertEqual(data["personal"][group]["rows"], 16)
            recovery = data["offline"][group]["recovery24"]
            self.assertFalse(recovery["interrupted"]["backupIncludesPersonal"])
            self.assertTrue(recovery["interrupted"]["retryIncludesPersonal"])
            self.assertEqual(data["offline"][group]["pairedImportSchema"], {"check24": 25, "check25": 25})

    def test_service_captures_match_the_group_and_distinguish_http_from_offline(self):
        self.assertEqual(len(review.service_drivers(self.pins)), 18)
        for group in "CD":
            file = review.FOLDER / f"service-{group}.json"
            report = review.checked(file)
            links = review.checked(review.FOLDER / f"channels-{group}.json")
            data = review.service_report(self.matrix, self.pins, group, report, links, review.digest(file))
            self.assertEqual((data["initialPassed"], data["reconstructedCaptures"]), (15, 15))
            self.assertEqual(
                {k: v for k, v in data["samples"].items() if v}, {"python_import": 9, "restore_triggers": 22}
            )
            with self.assertRaises(ValueError):
                review.service_report(
                    self.matrix, self.pins, group, report, links | {"service": "old"}, review.digest(file)
                )

    def test_cannot_splice_retries_or_external_samples_into_the_migration_set(self):
        file = review.FOLDER / "service-C.json"
        report = review.checked(file)
        links = review.checked(review.FOLDER / "channels-C.json")
        for case in ("repeat", "adapted", "wrong-binary", "log", "samples", "missing", "extra", "source"):
            data = deepcopy(report)
            row = data["attempts"]["installed"][0]
            if case == "repeat":
                data["attempts"]["installed"].append(dict(row, mode="repeat"))
            elif case == "adapted":
                row["mode"] = "adapted"
            elif case == "wrong-binary":
                data["binarySha256"] = self.matrix["groups"]["D"]["binarySha256"]
            elif case == "log":
                row["capture"] = "0" * 64
            elif case == "samples":
                row["samples"] = False
            elif case == "missing":
                data["http"]["H079"]["mixed"]["rejected"]["404"].remove("python_import")
            elif case == "extra":
                data["http"]["H020"]["rust"]["checked"]["200"].append("installed")
            else:
                data["inventory"] = self.pins[review.BE]
            with self.subTest(case=case), self.assertRaises(ValueError):
                review.service_report(self.matrix, self.pins, "C", data, links, review.digest(file))

    def test_tables_with_old_storage_paths_still_require_the_007_engineering_runs(self):
        reference = review.reference_units(self.matrix, self.pins)
        self.assertEqual(len(reference["passed"]), 24)
        with self.assertRaises(ValueError):
            review.reference_units(self.matrix | {"batch": "older"}, self.pins)

    def test_fresh_setups_cannot_hide_the_h054_difference(self):
        reports = {
            name: review.checked(review.FOLDER / (name + ".json"))
            for name in ("batch-integrity", "preference-retention")
        }
        states = review.independent_states(self.matrix, self.pins, reports)
        self.assertEqual([states[g]["h054"]["damaged"] for g in "ABCD"], [200, 200, 404, 404])
        self.assertEqual([states[g]["h054"]["restored"] for g in "ABCD"], [200] * 4)
        reports["preference-retention"]["groups"]["B"]["steps"][0]["revisions"] = [1, 1]
        with self.assertRaises(ValueError):
            review.independent_states(self.matrix, self.pins, reports)

    def test_do_not_replace_first_failure_or_lose_a_mode(self):
        for case in ("replace", "duplicate", "omit", "mixed", "response", "scope"):
            data = review.checked(review.FOLDER / "recovery-AC.json")
            rows = data["results"]
            if case == "replace":
                rows[next(i for i, r in enumerate(rows) if "failure" in r)] = data["boundaryRechecks"][0]
            elif case == "duplicate":
                rows[-1] = rows[0]
            elif case == "omit":
                rows.pop()
            elif case == "mixed":
                rows[0]["runs"]["A"] = "different"
            elif case == "response":
                next(r for r in rows if r["state"] == "offline")["responses"] = 1
            else:
                rows[0]["checks"].pop()
            with self.subTest(case=case), self.assertRaises(ValueError):
                review.first_attempts(self.matrix, "AC", data)

    def test_no_false_trigger_success_or_premature_timeout(self):
        for change in ({"dials": 1}, {"waitMs": 4800}, {"epoch": "same"}):
            data = review.checked(review.FOLDER / "restore-triggers.json")
            data["results"][2]["stages"]["restartE00"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                review.restoration(self.matrix, self.pins, data)

    def test_mixed_batch_or_missing_receipt_cannot_complete_a_set(self):
        source = review.checked(review.FOLDER / "migration/extra.json")
        base = dict(batch=self.matrix["batch"], source=self.pins["main"], rust=self.pins[review.BE])
        for key, value in (("batch", "001"), ("results", source["results"][:-1]), ("probe", "changed")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.offline(self.matrix, base, source | {key: value}, supplement=True)
        source["results"][0]["refusalExit"] = True
        with self.assertRaises(ValueError):
            review.offline(self.matrix, base, source, supplement=True)

    def test_old_logins_and_unresolved_operations_are_not_discarded_silently(self):
        for field in ("web_sessions", "central_operations", "thread_plans"):
            data = review.checked(review.FOLDER / "inheritance/report.json")
            data["results"][1]["imported"][field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                review.inheritance(self.matrix, data)

    def test_authority_requires_separate_trials(self):
        data = review.checked(review.FOLDER / "reconcile-state.json")
        base = dict(batch=self.matrix["batch"], source=self.pins["main"], rust=self.pins[review.BE])
        data["trials"]["repeat"] = data["trials"]["first"]
        with self.assertRaises(ValueError):
            review.authority(self.matrix, base, data)


class Offline(unittest.TestCase):
    def test_only_reviewed_synthetic_script_and_selection(self):
        self.assertEqual(probe.CASES, extra.CASES)
        extra.drivers(review.TOOLS)
        with self.assertRaises(ValueError):
            probe.probe("readonly")
        with self.assertRaises(ValueError):
            extra.run(None, None, ("A",), ("readonly",))
        with self.assertRaises(ValueError):
            extra.run(None, None, ("D",), ("interrupted", "interrupted"))
        with patch.object(extra, "PROBE_SHA", "invalid"), self.assertRaises(ValueError):
            extra.drivers(review.TOOLS)

    def trial(self, response):
        with TemporaryDirectory() as tmp, patch("migration_review_lab.subprocess.run") as run:
            run.side_effect = [response]
            root = Path(tmp)
            row = extra.trial(root, root / "lab", root / "program", "C", "readonly")
            self.assertTrue((root / "C-readonly.private").is_file())
            args = run.call_args.args[0]
            self.assertIn("--unshare-net", args)
            self.assertIn("--unshare-pid", args)
            self.assertEqual(args.count("--bind"), 1)
            self.assertEqual(args[args.index("--bind") + 2], "/r")
            self.assertEqual(args[-2:], [extra.PROBE, "readonly"])
            self.assertEqual(run.call_args.kwargs["env"]["CODEX_RC_UPDATE_CHECKS"], "0")
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.assertLessEqual(run.call_args.kwargs["timeout"], 120)
            return row

    def test_failure_output_stays_private_and_keeps_its_exit(self):
        good = extra.encoded("readonly")
        self.assertTrue(self.trial(subprocess.CompletedProcess([], 0, good, b""))["passed"])
        for result, code in (
            (subprocess.CompletedProcess([], 0, good, b"detail"), 0),
            (subprocess.CompletedProcess([], 1, good, b""), 1),
            (subprocess.CompletedProcess([], 0, good + good, b""), 0),
            (subprocess.CompletedProcess([], 0, extra.encoded("interrupted"), b""), 0),
            (subprocess.TimeoutExpired([], 120, output=b"detail"), 124),
        ):
            row = self.trial(result)
            self.assertFalse(row["passed"])
            self.assertEqual(row["exit"], code)
            self.assertEqual(set(row), {"group", "case", "passed", "log", "exit"})


if __name__ == "__main__":
    unittest.main()
