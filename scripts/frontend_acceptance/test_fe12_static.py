"""Reject ambiguous or incomplete observations even when a suite title matched."""

from collections import Counter
import unittest

from fe11_browser import green_tap
from fe12_static_review import collect, location


class StaticEvidence(unittest.TestCase):
    def test_loop_cannot_borrow_neighbor(self):
        expected = "scripts/frontend_acceptance/case-probes.mjs:33"
        spec = "click:69x5,70x5@case-probes:33x1"
        counts = Counter({f"{location('click')}:{n}": 5 for n in (69, 70)})
        checks = collect("W07-400", spec, counts, {"W07-400": [expected]})
        self.assertEqual(len(checks), 3)
        for branches in (
            {},
            {"W07-401": [expected]},
            {"W07-400": [expected] * 2},
            {"W07-400": [expected + "0"]},
        ):
            with self.assertRaises(ValueError):
                collect("W07-400", spec, counts, branches)

    def test_incomplete_keyboard_loop(self):
        counts = Counter({f"{location('plan')}:302": 25, f"{location('plan')}:304": 5})
        with self.assertRaises(ValueError):
            collect("W19-509", "plan:302x26,304x5", counts, {})

    def test_skips_and_missing_summary(self):
        for ending in ("", "# SKIP unavailable", "# TODO pending"):
            with self.assertRaises(ValueError):
                green_tap(f"TAP version 13\n# Subtest: name\nok 1 - name {ending}\n")
