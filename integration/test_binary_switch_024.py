"""ABA and pre-switch snapshot evidence controls, no executable or real data."""

import json
import unittest

from binary_switch_024 import verify


class BinarySwitchTests(unittest.TestCase):
    def setUp(self):
        self.assets = {g: {"manifestSha256": g * 64} for g in "AB"}
        self.lines = ["Codex RC configuration is valid.", "HTTPS certificate SHA-256: " + "0" * 64]
        for step, group in enumerate("ABAA"):
            row = dict(
                step=step,
                group=group,
                before=(0, 1, 2, 1)[step],
                after=(1, 2, 2, 1)[step],
                width=(73, 86, 86, 73)[step],
                assets=self.assets[group],
            )
            self.lines.append("STEP " + json.dumps(row))
        self.lines.append("PASS: 5 v2 HTTP operations validated against the reference route models")

    def test_all_steps_required(self):
        verify("\n".join(self.lines), self.assets)
        for i in range(len(self.lines)):
            with self.assertRaises(ValueError):
                verify("\n".join(self.lines[:i] + self.lines[i + 1 :]), self.assets)

    def test_wrong_build_or_state_fails(self):
        for index, patch in [
            (3, {"assets": self.assets["A"]}),
            (4, {"before": 1}),
            (5, {"after": 2, "width": 86}),
        ]:
            lines = self.lines.copy()
            lines[index] = "STEP " + json.dumps(json.loads(lines[index][5:]) | patch)
            with self.assertRaises(ValueError):
                verify("\n".join(lines), self.assets)
