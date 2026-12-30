"""Offline checks for the new batch selectors. No replay or service is started."""

from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import candidate_controls as controls
from candidate_series import CANDIDATES


class CandidateControls(TestCase):
    def test_complete_batch_only(self):
        pins, pub = controls.fixed("010")
        self.assertEqual(
            (pub["batch"], pub["branches"][controls.FE]["commit"]), (CANDIDATES["010"][0], pins[controls.FE])
        )
        for number in ("001", "007", "008", "009", "", "../010"):
            with self.assertRaises(ValueError):
                controls.fixed(number)
        with patch.object(controls, "DRIVERS", "0" * 64), self.assertRaises(ValueError):
            controls.fixed("010")

    def test_no_overwrite_of_existing_fixtures(self):
        pins, _ = controls.fixed("010")
        originals = controls.plan_apply_fixture.INPUTS
        before = deepcopy(originals)
        cases = controls.driver("apply", pins).__globals__["install"].__globals__["INPUTS"]
        self.assertEqual(set(cases), {"010"})
        self.assertEqual(cases["010"], originals["007"])
        self.assertIsNot(cases["010"], originals["007"])
        self.assertIs(controls.driver("terminal", pins).__globals__["inputs"], controls.original)
        self.assertIs(controls.driver("messages", pins).__globals__["published"], controls.fixed)
        self.assertIsNot(controls.original, controls.terminal_states.inputs)
        self.assertIsNot(controls.fixed, controls.message_states.published)
        self.assertEqual(originals, before)
        self.assertNotIn("010", controls.message_states.BATCHES)
        with (
            patch.object(controls, "git", return_value=b"not the approved fixture"),
            self.assertRaises(ValueError),
        ):
            controls.fixture_inputs(pins)
        with self.assertRaises(ValueError):
            controls.driver("unknown", pins)
        with self.assertRaises(ValueError):
            controls.bound(controls.plan_apply.run, missing=True)

    def test_no_crossed_programs(self):
        pins, pub = controls.fixed("010")
        source = (dict(framework=pub["framework"]), pub["sources"], {})
        with (
            patch.object(controls, "joint_sources", return_value=(Path("pins"), pub["batch"], source)),
            patch.object(controls, "read_pins", return_value=pins),
            patch.object(controls.paired, "checked_group", return_value=(None, pub["groups"]["B"])),
        ):
            self.assertEqual(controls.assembly("010", Path("."), ["B"])[0], pins)
            for groups in ([], ["A"], ["B", "B"], ["X"]):
                with self.assertRaises(ValueError):
                    controls.assembly("010", Path("."), groups)
            source[0]["framework"] = {}
            with self.assertRaises(ValueError):
                controls.assembly("010", Path("."), ["B"])
