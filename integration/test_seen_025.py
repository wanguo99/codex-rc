"""No browser. Check that a prefix, wrong service and wrong order cannot pass 025."""

import unittest

from ab024_seen import MODES
from seen_025 import verify


def example(mode):
    rows = [line for case in MODES[mode] for line in ("Rust " + case, "PASS Rust " + case)]
    rows.append("PASS: 10 v2 HTTP operations validated against the reference route models")
    return "\n".join(rows)


class SeenTests(unittest.TestCase):
    def test_full_candidates_only(self):
        for mode in ("natural", "replay"):
            log = example(mode)
            self.assertTrue(verify(mode, 0, log))
            self.assertFalse(verify(mode, 1, log))
            self.assertFalse(verify(mode, False, log))
            self.assertFalse(verify(mode, 0, log.replace("10 v2", "1 v2")))
            self.assertFalse(verify(mode, 0, log.replace("Rust", "Python")))
            self.assertFalse(verify(mode, 0, log.rsplit("\n", 1)[0]))
            self.assertFalse(verify(mode, 0, log.split("\n", 2)[2]))
            self.assertFalse(verify(mode, 0, log + "\nroute.continue: Route is already handled!"))

    def test_both_orders_including_conflict(self):
        log = example("replay")
        self.assertFalse(verify("replay", 0, example("natural")))
        self.assertFalse(verify("natural", 0, log))
        self.assertFalse(verify("replay", 0, log.replace("failed-control", "failed-history")))
        self.assertFalse(verify("replay", 0, log.replace("PASS Rust saved-control", "")))
