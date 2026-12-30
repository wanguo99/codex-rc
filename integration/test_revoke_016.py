"""Keep the real first-request choice and require delivery and retirement evidence."""

import unittest
from copy import deepcopy

import revoke_016 as r
import revoke_016_results as audit
from scripts.build.common import read


class Terminal(unittest.TestCase):
    def test_new_selection(self):
        data = r.projected()
        self.assertEqual(len(data), 6)
        self.assertEqual(r.suite("late"), r.suite("again"))
        for mode in r.MODES:
            source = r.suite(mode)
            for part in (
                b"response.request() === first",
                b"assert.equal(first.method(), 'GET')",
                b"assert.equal(fresh.manageable, change !== 'revoked')",
                b"probe?.select(response, row)",
                b"probe?.release()",
                b"check([open, 'close'])",
            ):
                self.assertIn(part, source)
            self.assertNotIn(b"probe.condition", source)
        self.assertEqual(len(set(r.profiles(r.LANE))), 16)

    def test_selection_and_zero_writes(self):
        original = read(audit.BEFORE)["lanes"]["observer"]["first"]["results"]
        key = "B-chromium-late"
        with self.assertRaises(ValueError):
            audit.stages(key, original[key]["evidence"])
        matched = original["B-chromium-matched"]["evidence"] | dict(mode="late")
        key = "B-chromium-again"
        audit.stages(key, matched)
        for bad in (
            dict(selected=matched["held"]),
            dict(selectedGrant=True),
            dict(writes=1),
            dict(socketClosed=False),
            dict(checked=False),
        ):
            with self.assertRaises(ValueError):
                audit.stages(key, matched | bad)
        tampered = deepcopy(matched)
        tampered["observations"][-1]["status"] = 500
        with self.assertRaises(ValueError):
            audit.stages(key, tampered)
