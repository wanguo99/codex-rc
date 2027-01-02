"""Keep the 019 H091 control distinct from the legacy retained-card verdict."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from batch import ROOT, read_pins
import decision_069 as probe
from scripts.build.common import digest


class Decision069(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = ROOT / "docs/acceptance/019"
        cls.data = json.loads((folder / "decision-069.json").read_bytes())
        cls.matrix = json.loads((folder / "matrix.json").read_bytes())
        (cls.attempt,) = cls.data["attempts"]
        cls.rows = cls.attempt["rows"]

    def test_proof_and_distinct_attempt(self):
        self.assertEqual(self.data["pins"], read_pins(probe.web.PINS))
        self.assertEqual(self.data["batch"], self.matrix["batch"])
        self.assertEqual(self.attempt["runner"], digest(Path(probe.__file__)))
        self.assertEqual(self.attempt["state"], "failed")
        prior = json.loads((ROOT / "docs/acceptance/019/pending.json").read_bytes())
        self.assertNotIn(self.attempt["attempt"], {item["attempt"] for item in prior["attempts"]})
        script = sha256(probe.scripts()["control"]).hexdigest()
        keys = probe.inputs(["chromium"])
        for row, key in zip(self.rows, keys, strict=True):
            self.assertEqual(tuple(row[k] for k in ("group", "case", "engine", "view")), key)
            group = self.matrix["groups"][row["group"]]
            self.assertEqual(
                self.data["groups"][row["group"]], {k: group[k] for k in ("run", "frontendSha256")}
            )
            self.assertEqual(row["script"], script)
            self.assertEqual((row["exit"], row["tap"]["pass"]), (0, 2))
            for item, mobile in zip(row["observations"], (False, True), strict=True):
                self.assertIs(item["mobile"], mobile)
                self.assertEqual(item["reads"], [[1, 200], [2, int(row["case"])], [3, 200], [4, 200]])
                self.assertEqual(item["actions"], 0)
                self.assertEqual(item["errors"], 0)
                self.assertEqual(item["conforms"], probe.verdict(item, item["detail"]))

    def test_visible_disabled_choices_are_a_difference(self):
        for row in self.rows[::2]:
            self.assertEqual(row["state"], "difference")
            for item in row["observations"]:
                self.assertTrue(probe.old.matches(item))
                detail = item["detail"]
                self.assertTrue(detail["command"] and detail["reason"] and detail["pointer"])
                self.assertEqual((detail["visibleChoices"], detail["disabled"]), (2, 2))
                self.assertEqual(detail["manual"], 3)
                self.assertTrue(detail["editable"] and item["snapshot"]["draft"])
                self.assertFalse(item["conforms"])

    def test_404_keeps_distinct_withdrawal_rules(self):
        for row in self.rows[1::2]:
            for item in row["observations"]:
                self.assertEqual(item["status"], 404)
                self.assertEqual(item["snapshot"]["cards"], 0)
                self.assertNotIn("manual", item["detail"])
                self.assertEqual(item["conforms"], row["group"] == "B")

    def test_synthetic_conforming_503_requires_manual_read_and_no_stale_input(self):
        # Exercise the predicate in memory only. No candidate gets credit from this sample.
        item = deepcopy(self.rows[0]["observations"][0])
        item["snapshot"]["cards"] = 0
        detail = item["detail"]
        detail.update(
            oldTitle=False,
            command=False,
            reason=False,
            choices=0,
            visibleChoices=0,
            disabled=0,
            explicit=True,
            pointer=False,
        )
        self.assertTrue(probe.verdict(item, detail))
        for mutation in (
            {"manual": 4},
            {"choices": 1},
            {"reason": True},
            {"explicit": False},
            {"reenabled": 0},
            {"editable": False},
        ):
            self.assertFalse(probe.verdict(item, dict(detail, **mutation)))
        for mutation in ({"actions": 1}, {"draftRestored": False}, {"reads": [[1, 200], [3, 200]]}):
            self.assertFalse(probe.verdict(dict(item, **mutation), detail))
