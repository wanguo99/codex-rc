"""Prove that the alternate paths keep the original Rust checks and first failures."""

import ast
from collections import Counter
from hashlib import sha256
from pathlib import Path
import unittest

from batch import BE, ROOT, git
from decision_service_results import load
import import_022 as probe
import import_022_margin as controls
import import_022_margin_results as archive
from scripts.build.common import digest


def checks(text):
    return Counter(
        ast.dump(node)
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "check"
    )


class Margin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins, _ = probe.reviewed(probe.original.IDENTITY)
        cls.raw = git(ROOT, "show", cls.pins[BE] + ":" + probe.FILE)

    def test_keep_original_guards(self):
        original = checks(self.raw)
        for transform in controls.INPUTS.values():
            script = transform(self.raw)
            compile(script, probe.FILE, "exec")
            self.assertFalse(original - checks(script))
            self.assertIn('if case == "temporary_check":\n                checkpoint(state, False)', script)
        account = controls.account(self.raw)
        self.assertIn("raise first", account)
        self.assertIn("except CheckFailed as err:", account)
        self.assertLess(account.index("await restart_extended("), account.index("raise first"))
        retry = controls.margin(self.raw).split("async def same_device(")[1].split(controls.START)[0]
        self.assertNotIn("login(", retry)
        self.assertEqual(retry.count("await reconnect("), 1)
        self.assertEqual(retry.count("await workspace("), 3)
        self.assertNotIn("UPDATE ", retry)

    def test_reject_missing_or_mixed_signals(self):
        for bad in ("", "MARGIN recovered 1 1", "MARGIN unknown 1", "MARGIN before 3 3 1 2 0 0"):
            with self.assertRaises(ValueError):
                archive.observations(bad)
        flags = archive.observations("MARGIN missing 1 0 0\nMARGIN changed 1 1 1 1 1")
        for case, expected in (("changed_account", "revalidate"), ("temporary_check", "checkpoint")):
            with self.assertRaises(ValueError):
                archive.sequence(flags, case, case, expected)
        with self.assertRaises(ValueError):
            archive.sequence(flags, "changed_account", "changed_account", None)

    def test_fixed_sources_and_outcomes(self):
        data = load(controls.OUTPUT.with_name("import-margin.json"))
        matrix = load(controls.OUTPUT.with_name("matrix.json"))
        self.assertEqual(data["pins"], self.pins)
        self.assertEqual(data["batch"], matrix["batch"])
        self.assertEqual(data["prior"], digest(controls.OUTPUT))
        self.assertEqual(data["entry"], digest(Path(controls.__file__)))
        self.assertEqual(data["originalFixture"], probe.VERIFY)
        self.assertEqual(data["contract"], probe.original.CURRENT)
        prior = controls.source_rows()
        self.assertEqual([row["case"] for row in data["rows"]], list(prior))
        seen = set()
        for row in data["rows"]:
            case = row["case"]
            first, repeat = prior[case]
            self.assertEqual(row["first"], first["attempt"])
            self.assertEqual(row["diagnosticPrior"], repeat["attempt"])
            seen.update((row["first"], row["diagnosticPrior"], row["attempt"]))
            d = matrix["groups"]["D"]
            self.assertEqual(row["group"], "D")
            self.assertEqual(row["run"], d["run"])
            self.assertEqual(row["web"], d["frontendSha256"])
            self.assertEqual(row["binary"], d["binarySha256"])
            self.assertEqual(row["selector"], first["selector"])
            self.assertTrue(row["diagnostic"])
            self.assertEqual(row["exit"], 1)
            result = row["service"]
            script = controls.INPUTS[case](self.raw).encode()
            self.assertEqual(result["fixture"], sha256(script).hexdigest())
            self.assertEqual(result["exit"], 1)
            self.assertEqual(result["cases"], [])
            self.assertEqual(result["statuses"], [])
            self.assertNotIn("capture", result)
            events = result["events"]
            archive.sequence(events, case, case, result["failure"]["point"])
            if case == "temporary_check":
                self.assertEqual(result["failure"], {"point": "checkpoint", "line": 94})
                self.assertEqual(
                    events,
                    [
                        ["manual", 3, 3, 1, 2, 2],
                        ["before", 3, 3, 1, 2, 2],
                        ["after", 4, 4, 1, 3, 3],
                        ["recovered", 1, 1, 1],
                    ],
                )
            else:
                self.assertEqual(result["failure"], {"point": "revalidate", "line": 382})
                self.assertEqual(
                    events, [["missing", 1, 0, 0], ["changed", 1, 1, 1, 1, 1], ["noTransfer", 1, 1]]
                )
        self.assertEqual(len(seen), 6)
