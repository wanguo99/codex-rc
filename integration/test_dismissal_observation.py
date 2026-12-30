"""Check the frozen W18-490 split and the separate same-key dismissal observations."""

from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from batch import git
import dismissal_observation as lab


def records(name, case):
    path = lab.PUBLIC / (name + ".jsonl")
    return [row for line in path.read_text().splitlines() if (row := json.loads(line))["case"] == case]


def evidence():
    return json.loads((lab.PUBLIC / "dismissal.json").read_bytes())


class Dismissal(unittest.TestCase):
    def test_three_007_diagnostics_keep_the_intermittent_failure(self):
        folder = lab.PUBLIC.parent / "007"
        matrix = json.loads((folder / "matrix.json").read_bytes())
        pins = {n: branch["commit"] for n, branch in matrix["branches"].items()}
        for index in (1, 2, 3):
            data = json.loads((folder / f"dismissal-{index}.json").read_bytes())
            self.assertEqual(data["pins"], pins)
            self.assertEqual(data["batch"], matrix["batch"])
            self.assertEqual(data["matrixSha256"], lab.digest(folder / "matrix.json"))
            self.assertEqual(data["driverSha256"], lab.digest(Path(lab.__file__)))
            self.assertEqual((data["issue"], data["kind"]), ("INT-047", "independent-diagnostic"))
            self.assertEqual(data["measured"], evidence()["measured"])
            self.assertEqual(data["scripts"], lab.PINS)
            self.assertEqual([r["group"] for r in data["results"]], ["A", "C"])
            for row in data["results"]:
                group = row["group"]
                for field, actual in data["programs"][group].items():
                    self.assertEqual(actual, matrix["groups"][group][field])
                self.assertTrue(row["assets"])
                failure = index == 3 and group == "A"
                obs = lab.validate(row["observed"])
                self.assertEqual(row["passed"], not failure)
                self.assertEqual(row["exit"], int(failure))
                self.assertEqual(obs["requests"], [0, 2])
                self.assertEqual([p["enabled"] for p in obs["peers"]], [not failure, True])
                if failure:
                    self.assertEqual(row["failure"], "W18-490")
                    self.assertEqual([p["details"] for p in obs["peers"]], [0, 5])

    def test_both_fixed_frontends_use_identical_measurement_points(self):
        for batch in ("001", "007"):
            pins = lab.read_pins(lab.ROOT / f"integration/batches/{batch}.json")
            for name, checksum in lab.PINS.items():
                raw = git(lab.ROOT, "show", f"{pins[lab.FE]}:scripts/frontend_acceptance/{name}")
                self.assertEqual(lab.sha256(raw).hexdigest(), checksum)
                if name == lab.PROBE:
                    self.assertEqual(lab.sha256(lab.observe(raw)).hexdigest(), evidence()["measured"])

    def test_independent_007_inputs_reject_other_batches_and_swapped_programs(self):
        folder = lab.ROOT / "docs/acceptance/007"
        pins = lab.read_pins(lab.ROOT / "integration/batches/007.json")
        matrix = json.loads((folder / "matrix.json").read_bytes())
        old = json.loads((lab.PUBLIC / "matrix.json").read_bytes())
        version = json.loads((folder / "versions.json").read_bytes())
        freeze = json.loads((folder / "freeze.json").read_bytes())
        groups = matrix["groups"]
        original = groups["A"]
        binding = dict(
            main=lab.MAIN,
            commit=pins[lab.FE],
            batch=matrix["batch"],
            group="A",
            sha256=original["frontendSha256"],
            run=original["run"],
            web=matrix["sources"]["frontend"]["tree"],
            python=matrix["sources"]["backend"]["tree"],
        )
        lock = git(lab.ROOT, "show", lab.MAIN + ":frontend/package-lock.json")

        def fixtures(repo, commit, app, paths):
            if "frontend" in paths:
                self.assertEqual(commit, lab.MAIN)
                (app / "frontend").mkdir()
                (app / "frontend/package-lock.json").write_bytes(lock)
            else:
                self.assertEqual(commit, pins[lab.FE])
                src = app / "scripts/frontend_acceptance"
                src.mkdir(parents=True)
                for name in lab.PINS:
                    (src / name).write_bytes(
                        git(repo, "show", f"{commit}:scripts/frontend_acceptance/{name}")
                    )

        with (
            TemporaryDirectory() as tmp,
            patch.object(lab, "context", return_value=(version, matrix["sources"], freeze)) as context,
            patch.object(lab, "checked_group", side_effect=lambda path, src, g: (path / g, groups[g])),
            patch.object(lab, "manifest", return_value={"sha256": binding["sha256"]}),
            patch.object(lab, "extract", side_effect=fixtures),
            patch.object(lab, "subprocess") as process,
        ):
            root = Path(tmp).resolve()
            web = root / "history" / "frontend"
            package = web / "node_modules/playwright/package.json"
            package.parent.mkdir(parents=True)
            package.write_text('{"version":"1.65.0"}')
            (web / "package-lock.json").write_bytes(lock)
            path = web.parent / ".local/binding.json"
            path.parent.mkdir()
            path.write_text(json.dumps(binding))
            programs, report = lab.setup(root, root / "matrix", web, "007")
            self.assertEqual(list(programs), ["A", "C"])
            self.assertEqual(report["results"], [])
            self.assertEqual(report["kind"], "independent-diagnostic")
            self.assertEqual(report["issue"], "INT-047")
            self.assertEqual(report["pins"], pins)
            self.assertEqual(report["measured"], evidence()["measured"])
            self.assertEqual(report["batch"], matrix["batch"])
            self.assertEqual(process.run.call_count, 1)
            self.assertEqual(process.run.call_args.args[0][:2], ["node", "--check"])
            for field in binding:
                path.write_text(json.dumps(binding | {field: "wrong"}))
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "browser dependencies"):
                    lab.inputs(root, web, "007")
            path.write_text(json.dumps(binding))
            for batch in ("001", "006"):
                with self.assertRaises(ValueError):
                    lab.inputs(root, web, batch)
            for group in "AC":
                with (
                    patch.dict(groups, {group: old["groups"][group]}),
                    self.assertRaisesRegex(ValueError, "program"),
                ):
                    lab.inputs(root, web, "007")
            context.return_value = (version, matrix["sources"], freeze | {"versions": old["versions"]})
            with self.assertRaisesRegex(ValueError, "Wrong batch"):
                lab.inputs(root, web, "007")

    def test_keep_first_runs_and_separate_coalesced(self):
        for files, case, failed, last in (
            (("extended", "extended-touch", "extended-other"), lab.CASE, "A", "FE7-dismissal-return"),
            (("core", "mobile", "other"), "coalesced", "AC", "FE7-coalesced-index"),
        ):
            rows = [r for name in files for r in records(name, case)]
            self.assertCountEqual(
                [(r["group"], r["engine"], r["view"]) for r in rows],
                product("ABCD", ("chromium", "webkit", "firefox"), ("desktop", "touch")),
            )
            for r in rows:
                self.assertEqual(r["batch"], lab.BATCH)
                self.assertTrue(r["assets"])
                self.assertEqual(r["passed"], r["group"] not in failed)
                if not r["passed"]:
                    self.assertEqual((r["failure"], r["checks"][-1]), ("W18-490", last))
                if case == lab.CASE:
                    self.assertEqual(r["checks"], lab.DONE if r["passed"] else lab.START)
        details = records("goal-clauses", lab.CASE)
        self.assertCountEqual([r["group"] for r in details], "ABCD")
        for r in details:
            self.assertEqual((r["engine"], r["view"]), ("chromium", "desktop"))
            if r["group"] == "A":
                self.assertEqual(r["failure"], "INT.detail.pending-dismissal.rows")
            else:
                self.assertTrue(r["passed"])

    def test_no_unreviewed_source_or_extra_fields(self):
        with self.assertRaises(ValueError):
            lab.observe(b"unreviewed")
        row = evidence()["results"][0]["observed"]
        for path, value in (
            (("reason",), "private"),
            (("same",), True),
            (("requests",), [False, 2]),
            (("requests",), [0, 3]),
            (("peers", 0, "latest"), True),
            (("peers", 0, "restoredReplies"), 1),
            (("peers", 0, "enabled"), True),
            (("peers", 0, "dom", "prompt"), "private"),
            (("peers", 1, "last", "stableKey"), 1),
            (("peers", 1, "read", "text"), "private"),
            (("peers", 1, "read", "pending"), -2),
            (("peers", 1, "read", "pending"), 0),
            (("peers", 1, "valid"), False),
        ):
            test = deepcopy(row)
            entry = test
            for key in path[:-1]:
                entry = entry[key]
            entry[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                lab.validate(test)
        other = evidence()["results"][1]["observed"]
        other["peers"][1]["read"]["freshVersion"] = False
        with self.assertRaises(ValueError):
            lab.validate(other)

    def test_batch_and_frozen_script_measurement(self):
        data = evidence()
        pins = lab.read_pins(lab.ROOT / "integration/batches/001.json")
        ledger = json.loads((lab.PUBLIC / "matrix.json").read_bytes())
        self.assertEqual(data["fe"], pins[lab.FE])
        self.assertEqual(data["rust"], pins[lab.BE])
        self.assertEqual(data["main"], pins["main"])
        self.assertEqual(data["batch"], ledger["batch"])
        self.assertEqual(data["scripts"], lab.PINS)
        self.assertEqual(data["measured"], "6ae097ab935f368fb040b60b341046458a8cbc648289888da38c2fba406e89dc")
        self.assertEqual((data["case"], data["view"], data["engine"]), (lab.CASE, "desktop", "chromium"))
        self.assertEqual(data["playwright"], "1.65.0")
        self.assertEqual([r["group"] for r in data["results"]], ["A", "C"])
        for g in "AC":
            proof = ledger["groups"][g]
            self.assertEqual(
                data["programs"][g],
                {k: proof[k] for k in ("run", "binarySha256", "frontendFiles", "frontendSha256")},
            )
        self.assertEqual(data["programs"]["A"]["frontendSha256"], data["programs"]["C"]["frontendSha256"])
        for row in data["results"]:
            (first,) = [x for x in records("extended", lab.CASE) if x["group"] == row["group"]]
            self.assertEqual(row["backend"], lab.MODE[row["group"]])
            self.assertEqual(first["run"], data["programs"][row["group"]]["run"])
            for key in ("browser", "assets", "checks", "passed", "exit", "failure"):
                self.assertEqual(row.get(key), first.get(key))
            for stream in ("stdout", "stderr"):
                self.assertRegex(row[stream], r"^[a-f0-9]{64}$")

    def test_two_roles_one_missing_read_and_no_unexpected_writes(self):
        a, c = evidence()["results"]
        self.assertFalse(a["passed"])
        self.assertTrue(c["passed"])
        expected = dict(
            validScope=True,
            attached=True,
            uncertain=False,
            attention=True,
            pending=1,
            asyncQuestion=True,
            stableKey=True,
            stableId=True,
            freshVersion=True,
            restored=True,
            revised=False,
        )
        for row in (a, c):
            counter = lab.validate(row["observed"])
            self.assertTrue(counter["clean"])
            self.assertEqual((counter["ids"], counter["requests"]), (2, [0, 2]))
            self.assertEqual(counter["same"], row["passed"])
            self.assertEqual(counter["reason"], "none" if row["passed"] else "until")
            for n, peer in enumerate(counter["peers"]):
                self.assertEqual(peer["indexes"], 1 if row["passed"] else 3)
                self.assertEqual(peer["details"], 1 if row["passed"] else [0, 5][n])
                for flag in ("latest", "valid", "visible", "enabled"):
                    self.assertEqual(peer[flag], row["passed"] or n == 1)
                if peer["latest"]:
                    self.assertEqual(peer["read"], expected)
                self.assertEqual("dom" in peer, not row["passed"])
        passive, actor = a["observed"]["peers"]
        self.assertEqual(passive["last"]["pending"], 0)
        self.assertFalse(passive["last"]["attention"])
        self.assertTrue(passive["last"]["validScope"])
        self.assertEqual(actor["last"], expected)
        for rec, num in ((passive, 0), (actor, 1)):
            self.assertEqual(rec["restoredReplies"], rec["details"])
            self.assertEqual(rec["dom"]["prompt"], bool(num))
            for key in ("docks", "buttons", "enabled"):
                self.assertEqual(rec["dom"][key], num)


if __name__ == "__main__":
    unittest.main()
