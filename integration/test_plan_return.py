"""Regression tests for the old Python-disabled failure and its independent body control."""

import json
from pathlib import Path
import unittest

import plan_return_results as results


class PlanReturn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.probe = results.probe
        cls.data = results.read(results.DOC / "plan-return.json")
        cls.rows = {r["mode"]: r for r in cls.data["attempts"]}
        cls.script = b"async function readPlan(\nawait panel.waitFor({ state: 'detached' })\nasync function backFromMenu("

    def test_source_and_stage(self):
        d = self.data
        self.assertEqual(d["reader"], results.digest(Path(results.__file__)))
        self.assertEqual(d["driver"], results.digest(Path(self.probe.__file__)))
        self.assertEqual(d["history"]["phase"], "Python disabled")
        self.assertEqual(d["history"]["waitLine"], 249)
        self.assertEqual([r["mode"] for r in d["attempts"]], list(self.probe.MODES))
        self.assertEqual(self.rows["raw"]["original"], self.rows["raw"]["probe"])
        self.assertEqual(self.rows["hit"]["probe"], self.rows["repeat"]["probe"])
        self.assertNotEqual(self.rows["hit"]["source"], self.rows["repeat"]["source"])

    def test_default_swipe_and_menu_wait_are_independent(self):
        raw = "Python disabled\n" + results.FAILURE + " TimeoutError line 2 blocked []"
        self.assertEqual(results.facts(raw, "raw", 1, self.script)["state"], "plan-timeout")
        for line in [
            raw.replace("line 2", "line 3"),
            raw.replace(self.probe.STAGE, "default swipe to plan and back"),
        ]:
            row = results.facts(line, "raw", 1, self.script)
            self.assertEqual(row["state"], "other-failure")
            self.assertIsNone(row["nativeWrites"])
        with self.assertRaises(ValueError):
            results.facts(raw.replace("Python", "Rust"), "raw", 1, self.script)

    def test_no_timeout_inference_without_matching_touch(self):
        hit = self.rows["hit"]["hit"]
        timing = {k: v for k, v in hit.items() if k not in ("reads", "revision")}
        old = "Python disabled\nINT061_TOUCH " + json.dumps(hit) + "\n" + results.FAILURE + " timing "
        text = old + json.dumps(timing) + " TimeoutError line 2 blocked []"
        self.assertEqual(results.facts(text, "hit", 1, self.script)["classification"], "control-blocked")
        for changed in [
            text.replace(json.dumps(timing), json.dumps(timing | {"swipe": 2})),
            text + "\nINT061_DETACHED",
        ]:
            with self.assertRaises(ValueError):
                results.facts(changed, "hit", 1, self.script)

    def test_reject_invalid_input_and_unchecked_return(self):
        hit = self.rows["repeat"]["hit"]
        for invalid in (hit | {"x": True}, hit | {"label": "unexpected"}, hit | {"move": -1}):
            with self.assertRaises(ValueError):
                results.counters(json.dumps(invalid))
        text = "\n".join(
            [
                "Python disabled",
                "INT061_TOUCH " + json.dumps(hit),
                "INT061_DETACHED",
                "INT061_RETURNED",
                results.SUCCESS,
                "PASS Python disabled",
            ]
        )
        self.assertEqual(results.facts(text, "repeat", 0, self.script)["classification"], "body-return")
        for bad in ("INT061_DETACHED", "INT061_RETURNED", results.SUCCESS):
            with self.assertRaises(ValueError):
                results.facts(text.replace(bad, ""), "repeat", 0, self.script)
