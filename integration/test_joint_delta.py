"""A repeated success cannot overwrite the original failure."""

import unittest

import joint
import joint_delta as delta


class JointDelta(unittest.TestCase):
    def test_states(self):
        states = [
            delta.transition(a, b) for a, b in [(True, True), (False, True), (True, False), (False, False)]
        ]
        self.assertEqual(states, list(delta.CHANGES))
        with self.assertRaises(ValueError):
            delta.transition(True, 0)

    def test_keep_original(self):
        first = dict(group="D", case="delivery", engine="webkit", view="touch", passed=True, browser="1")
        failed = first | dict(passed=False)
        self.assertEqual(delta.observation(first, failed, ["通过"]), delta.CHANGES[2])
        for row, rep in [
            (failed, None),
            (first, ["通过"]),
            (failed | dict(engine="firefox"), ["通过"]),
            (failed | dict(browser="2"), ["通过"]),
        ]:
            with self.assertRaises(ValueError):
                delta.observation(first, row, rep)

    def test_scopes(self):
        index, _ = delta.contexts()
        scopes = {(g, c) for suite in joint.SUITES.values() for g, c, _, _ in suite.scope()}
        self.assertFalse(set(index) - scopes)
        self.assertIn("INT-008", index["B", "uploads"])
        self.assertNotIn("INT-008", index["A", "uploads"])
