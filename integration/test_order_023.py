"""Check crossed replies, stale read windows and independent 023 fixture identities."""

from copy import deepcopy
import unittest

from batch import FE, ROOT, git, read_pins
import order_023 as driver
import order_023_drag as drag
import order_023_results as reader


class Ordering(unittest.TestCase):
    def test_device_conflict_precedes_the_final_write(self):
        wire = [
            [1, 1, "request", 1, "H114"],
            [2, 1, "response", 1, 200],
            [3, 1, "request", 2, "H114"],
            [4, 2, "request", 3, "H114"],
            [5, 2, "response", 3, 200],
            [6, 1, "response", 2, 409],
            [7, 1, "request", 4, "H114"],
            [8, 1, "failed", 4],
        ]
        self.assertEqual([e[5] for e in reader.writes("ranks-confirm", wire)], [200, 409, 200, "failed"])
        for i, edit in (
            (4, [5, 1, "response", 2, 409]),
            (5, [6, 1, "response", 2, 200]),
            (7, [8, 1, "response", 4, 200]),
        ):
            with self.assertRaises(ValueError):
                reader.writes("ranks-confirm", wire[:i] + [edit] + wire[i + 1 :])
        wrong = deepcopy(wire)
        wrong[4][1:], wrong[5][1:] = wrong[5][1:], wrong[4][1:]
        with self.assertRaises(ValueError):
            reader.writes("ranks-confirm", wrong)

    def test_seen_ack_must_arrive_before_second_order(self):
        wire = []
        for seq, route in enumerate(["H114", "H074", "H074", "H114", "H074"], 1):
            wire.append([2 * seq, 1, "request", seq, route])
            wire.append([2 * seq + 1, 1, "response", seq, 200] if seq < 5 else [11, 1, "failed", 5])
        self.assertEqual(len(reader.writes("ranks-seen", wire)), 5)
        early = deepcopy(wire)
        early[5][1:], early[6][1:] = early[6][1:], early[5][1:]
        for bad in (early, wire[:-1], wire + [[12, 1, "request", 6, "H114"], [13, 1, "response", 6, 200]]):
            with self.assertRaises(ValueError):
                reader.writes("ranks-seen", bad)

    def test_drag_controls_are_additive(self):
        pin = read_pins(driver.CONFIG)[FE]
        raw = git(ROOT, "show", pin + ":" + drag.FIXTURE)
        probe = drag.adapt(raw).decode()
        self.assertEqual(probe.count("await verifySource(ctx,"), 2)
        self.assertTrue(all(line in probe for line in raw.decode().splitlines()))
        with self.assertRaises(ValueError):
            drag.adapt(raw + b"\n")
        with self.assertRaises(ValueError):
            driver.prepare(ROOT, ["clients", "ranks-confirm", "ranks-seen"], "D")
