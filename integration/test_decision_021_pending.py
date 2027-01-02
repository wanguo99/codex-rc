"""Keep inline selection, overlay restoration and 019 history distinct from the new candidate."""

from hashlib import sha256
import json
from pathlib import Path
import unittest

from batch import ROOT, read_pins
import decision_021_pending as probe
from scripts.build.common import digest


class Pending021(unittest.TestCase):
    def test_scenarios_share_the_denial_but_not_a_selector(self):
        scripts = probe.scripts()
        self.assertEqual(scripts["approval"], probe.previous.scripts()["control"])
        self.assertEqual(len(set(scripts.values())), len(probe.CASES))
        self.assertIn(b"controls.questionMode = true", scripts["question"])
        self.assertIn("请选择合成选项".encode(), scripts["question"])
        self.assertIn("查看待处理交互".encode(), scripts["popup"])
        self.assertNotIn(b"autoInteractionPopup:false", scripts["popup"])
        for content in scripts.values():
            self.assertIn(b"r.request() === manual", content)
            self.assertIn(b"window.__h091Click = event.isTrusted", content)
        for bad in ([], ["question", "question"], ["old"]):
            with self.assertRaises(ValueError):
                probe.inputs(bad)

    def test_new_receipts(self):
        result = json.loads((ROOT / "docs/acceptance/021/pending.json").read_bytes())
        matrix = json.loads((ROOT / "docs/acceptance/021/matrix.json").read_bytes())
        prior = json.loads((ROOT / "docs/acceptance/019/decision-069.json").read_bytes())
        self.assertNotIn(result["attempt"], {r["attempt"] for r in prior["attempts"]})
        self.assertNotEqual(result["groups"]["B"]["frontendSha256"], prior["groups"]["B"]["frontendSha256"])
        self.assertEqual(set(result["groups"]), {"B"})
        self.assertEqual(result["batch"], matrix["batch"])
        self.assertEqual(
            result["groups"]["B"],
            {k: matrix["groups"]["B"][k] for k in ("run", "frontendSha256", "binarySha256")},
        )
        self.assertEqual(result["runner"], digest(Path(probe.__file__)))
        self.assertEqual(result["batch"], probe.BATCH)
        self.assertEqual(result["pins"], read_pins(probe.PINS))
        self.assertFalse(result["serviceStarted"])
        self.assertEqual(result["state"], "failed")
        scripts = probe.scripts()
        for row, key in zip(result["rows"], probe.inputs(list(probe.CASES)), strict=True):
            self.assertEqual(tuple(row[k] for k in ("group", "case", "engine", "view")), key)
            kind, status = row["case"].split("-")
            self.assertEqual(row["script"], sha256(scripts[kind]).hexdigest())
            self.assertEqual(row["tap"]["tests"], 2)
            self.assertEqual((row["tap"]["pass"], row["exit"]), (2, 0))
            self.assertEqual(row["state"], "difference" if status == "503" else "passed")
            for observation, mobile in zip(row["observations"], (False, True), strict=True):
                self.assertIs(observation["mobile"], mobile)
                self.assertEqual(observation["status"], int(status))
                self.assertEqual(observation["actions"], 0)
                self.assertEqual(observation["errors"], 0)
                self.assertEqual(observation["step"], "complete")
                reads = [[1, 200], [2, int(status)], [3, 200]]
                if kind != "popup":
                    reads.append([4, 200])
                self.assertEqual(observation["reads"], reads)
                detail = observation["detail"].copy()
                if kind == "question":
                    detail["command"] = detail.pop("prompt")
                    detail["reason"] = detail.pop("firstChoice")
                self.assertEqual(probe.previous.verdict(observation, detail), observation["conforms"])
                if status == "503":
                    self.assertEqual(observation["recovered"], detail["manual"])
                    self.assertTrue(detail["command"] and detail["reason"])
                    self.assertTrue(
                        detail["pointer"] and detail["editable"] and observation["snapshot"]["draft"]
                    )
                    self.assertTrue(detail["genericReadError"] and detail["blockedNotice"])
                    self.assertFalse(detail["explicit"])
                    self.assertEqual((detail["visibleChoices"], detail["disabled"]), (2, 2))
                    self.assertFalse(observation["conforms"])
                else:
                    self.assertTrue(observation["conforms"])
