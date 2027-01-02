"""Keep paired Rust C/D evidence separate from the A/B run and from each clients pilot."""

from itertools import product
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT
from prepare_matrix import extract
from scripts.build.common import digest
import supplement_018_goal as dual
import supplement_018_goal_cancel as observe
import supplement_018_goal_identity as identity
import supplement_018_goal_traffic as traffic

BASE = ROOT / "docs/acceptance/018"


class GoalScope(unittest.TestCase):
    def test_source_is_fixed_before_rust_and_identity_inputs(self):
        for prepare, case, hashes in (
            (
                dual.prepare,
                "scope-revoke",
                (
                    "7941d652f70eb608af0c9607001cf71d4a1504c287ae43fed9234e9ffcc53309",
                    "077b0266b12022ffa460f2ab8d05f9713b44bfd13d107c6f3b0329300235c578",
                ),
            ),
            (
                identity.prepare,
                identity.CASE,
                (
                    "939e49c2a67fca032b630dbbdb7a0d53b7e619035de4517be6d80b1d2bdb078c",
                    "3ac985202d8da19c1b723ce4b1601b07603173b14d62fc3438a4e3f2e40768b0",
                ),
            ),
        ):
            with TemporaryDirectory() as directory:
                root = Path(directory)
                extract(ROOT, dual.fixed()[FE], root, ("scripts/frontend_acceptance",))
                prepare(root, ["clients", case], "C")
                py = root / "scripts/frontend_acceptance" / (dual.DRIVER + ".py")
                mjs = py.with_suffix(".mjs")
                self.assertEqual((digest(py), digest(mjs)), hashes)
                compile(py.read_text(), py.name, "exec")
                subprocess.run(["node", "--check", mjs], check=True)
                with self.assertRaises(ValueError):
                    prepare(root, ["clients", case], "C")

    def evidence(self, name, cases, engines=("chromium",)):
        folder = BASE / name
        runs = json.loads((folder / "runs.json").read_bytes())
        matrix = json.loads((BASE / "matrix.json").read_bytes())
        self.assertEqual(runs["pins"], dual.fixed())
        self.assertEqual(runs["batch"], matrix["batch"])
        self.assertEqual(set(runs["groups"]), set("CD"))
        for group, proof in runs["groups"].items():
            for key in ("frontendSha256", "binarySha256", "run"):
                self.assertEqual(proof[key], matrix["groups"][group][key])
        rows = list(map(json.loads, (folder / "paired.jsonl").read_bytes().splitlines()))
        keys = list(product("CD", ["clients", *cases], engines, ("desktop", "touch")))
        self.assertEqual([(r["group"], r["case"], r["engine"], r["view"]) for r in rows], keys)
        (attempt,) = runs["attempts"].values()
        self.assertEqual((attempt["count"], attempt["state"]), (len(rows), "finished"))
        for row in rows:
            self.assertEqual(row["attempt"], attempt["attempt"])
            self.assertEqual((row["state"], row["exit"]), ("passed", 0))
            self.assertRegex(row["raw"], r"^[0-9a-f]{64}$")
            self.assertRegex(row["trace"], r"^[0-9a-f]{64}$")
            if row["case"] != "clients":
                self.assertFalse(row["errors"])
                yield row

    def test_dual_registered_targets(self):
        for row in self.evidence("goal-scope", dual.CASES):
            report = dict(backend="rust", summary=False, case=row["case"][6:])
            self.assertTrue(dual.assess(row, report))
            self.assertFalse(dual.assess(row, dict(report, summary=True)))
            self.assertFalse(dual.assess(row, dict(report, backend="python")))
            self.assertFalse(dual.assess(dict(row, group="A"), report))
            if row["case"] == "scope-revoke":
                self.assertIn("INT.goal.denied.404", row["checks"])
                self.assertFalse(dual.assess(row, dict(report, case="details")))
            self.assertIn("INT.goal.http.0.0.0", row["checks"])

    def test_identity_browsers_bind_account_epoch_and_native_writes(self):
        for row in self.evidence("goal-identity-browsers", [identity.CASE], ("firefox", "webkit")):
            self.assertTrue(identity.assess(row, dict(case="identity", backend="rust")))
            self.assertIn("INT.goal.http.0.0.0", row["checks"])
            self.assertIn("INT.goal.retired.1", row["checks"])

    def test_cross_browser_traffic_and_directory_comparison(self):
        receipts = {}
        for name, cases in (("goal-scope", dual.CASES), ("goal-identity", [identity.CASE])):
            for suffix, engines in (("", ["chromium"]), ("-browsers", ["firefox", "webkit"])):
                for r in self.evidence(name + suffix, cases, engines):
                    key = (r["attempt"], *(r[k] for k in traffic.replay.FIELDS))
                    receipts[key] = r
        self.assertEqual(len(receipts), 48)
        for row in map(json.loads, (BASE / "goal-traffic.jsonl").read_bytes().splitlines()):
            key = (row["attempt"], *(row[k] for k in traffic.replay.FIELDS))
            receipt = receipts.pop(key)
            self.assertEqual(row["trace"], receipt["trace"])
            self.assertTrue(row["complete"])
            self.assertEqual(row["state"], receipt["state"])
            self.assertEqual(row["order"], traffic.ORDER[row["case"]])
            self.assertEqual(row["readMarks"], [0, 0])
            self.assertEqual(row["extra"], [])
            self.assertTrue(all(row["readHeaders"][k] > 0 for k in traffic.READS))
            if row["case"] == identity.CASE:
                (window,) = row["reconnect"]
                events = [r for r in window["reads"] if r[2] == "H080"]
                starts = {r[1] for r in events if r[3] == "request"}
                headers = {r[1] for r in events if r[3:] == ["response", 200]}
                failed = {r[1] for r in events if r[3] == "failed"}
                self.assertEqual(starts, headers | failed)
                self.assertEqual(len(headers), 3)
                self.assertEqual(len(starts), 3 if row["group"] == "C" else 4)
                self.assertEqual(len(failed), 0 if row["group"] == "C" else 1)
        self.assertFalse(receipts)

    def test_diagnostics_use_independent_branches_and_preserve_native_checks(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            extract(ROOT, dual.fixed()[FE], root, ("scripts/frontend_acceptance",))
            cases = ["clients", *observe.CASES]
            with self.assertRaises(ValueError):
                observe.prepare(root, cases, "C")
            observe.prepare(root, cases, "D")
            for stem, expected in (
                (dual.DRIVER, "0432fb9c25aa00d449fecc8ee2c21abe0d8125a3e10f3eed8a6e71abfd279a0b"),
                ("goal_identity_pair", "3cf4d16975720fa772130da6def0eef3139e5cefe6ee23257c5ce796d8234f4e"),
            ):
                script = root / "scripts/frontend_acceptance" / (stem + ".py")
                self.assertIn("host.verify_reads()", script.read_text())
                compile(script.read_text(), script.name, "exec")
                page = script.with_suffix(".mjs")
                self.assertEqual(digest(page), expected)
                subprocess.run(["node", "--check", page], check=True)

    def test_missing_read_extra_write_and_wrong_target(self):
        for row in self.evidence("goal-scope", dual.CASES):
            report = dict(backend="rust", summary=False, case=row["case"][6:])
            for marker in (
                "FE8.H088.goal",
                "W19-022",
                "FE13.goalScope.peer",
                "INT.goal.beta.1.1.0",
                "INT.goal.http.0.0.0",
                "FE13.goalScope.native",
            ):
                checks = row["checks"].copy()
                checks[checks.index(marker)] = marker[:-1] + "1"
                self.assertFalse(dual.assess(dict(row, checks=checks), report))

    def test_account_prompt_and_new_session_cannot_substitute_for_each_other(self):
        for row in self.evidence("goal-identity", [identity.CASE]):
            report = dict(case="identity", backend="rust")
            self.assertTrue(identity.assess(row, report))
            self.assertFalse(identity.assess(row, dict(report, backend="python")))
            self.assertFalse(identity.assess(dict(row, case="scope-preview"), report))
            for marker in (
                "INT.goal.retired.1",
                "INT.goal.newAccount",
                "INT.goal.manual",
                "INT.goal.off",
                "INT.goal.again",
                "INT.goal.stale.409",
                "INT.goal.alpha-alternate.4.2.0",
                "INT.goal.http.0.0.0",
                "INT.goal.account.native",
                "FE8.H088.goal",
            ):
                checks = row["checks"].copy()
                checks[checks.index(marker)] = marker + "1"
                self.assertFalse(identity.assess(dict(row, checks=checks), report))

    def test_unknown_drivers_or_missing_templates(self):
        for generate in (dual.service, dual.browser, identity.browser, identity.service):
            with self.assertRaises(ValueError):
                generate("unknown input")
        with self.assertRaises(ValueError):
            dual.prepare(ROOT, ["scope-revoke"], "A")
        with self.assertRaises(ValueError):
            identity.prepare(ROOT, ["scope-preview"], "D")

    def test_cancellation_diagnostic_separate_from_primary_coverage(self):
        folder = BASE / "goal-cancel"
        runs = json.loads((folder / "runs.json").read_bytes())
        rows = list(map(json.loads, (folder / "paired.jsonl").read_bytes().splitlines()))
        (record,) = runs["attempts"].values()
        self.assertEqual((record["state"], record["count"]), ("finished", 3))
        self.assertEqual(runs["pins"], dual.fixed())
        self.assertEqual([r["case"] for r in rows], ["clients", *observe.CASES])
        for row in rows:
            self.assertEqual(row["attempt"], record["attempt"])
            self.assertEqual(
                (row["state"], row["group"], row["engine"], row["view"]),
                ("passed", "D", "chromium", "desktop"),
            )
        for row, case, route, counts, phase in (
            (rows[1], "details", "H070", "6.6.1.1.0.200.0", "1.0.2.0.2"),
            (rows[2], "identity", "H080", "5.5.1.1.0.0.0", "1.1.4.1.4"),
        ):
            report = dict(backend="rust", case=case, summary=False)
            self.assertTrue(observe.assess(row, report))
            marker = f"INT.observe.alpha.{route}.{counts}"
            self.assertIn(marker, row["checks"])
            self.assertIn(f"INT.phase.alpha.{route}.{phase}", row["checks"])
            wrong = dict(row, checks=[k.replace("observe.beta", "observe.alpha") for k in row["checks"]])
            self.assertFalse(observe.assess(wrong, report))
