"""Keep direct, blocked and alternate outcomes apart, including partial runs."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from current_order import install_order, order_result
from paired import summarize

SCOPE = "FE3.account.scope"


class Priority(unittest.TestCase):
    def test_initial_requires_timeout_and_late_plan(self):
        checks = ["W19-772.proposal", "W19-773.revision", "W19-358.timeout", "W19-105.afterTimeout", SCOPE]

        def passes(ids):
            row = dict(checks=[dict(id=k) for k in ids], engine="webkit", backend="rust", publicFiles=275)
            return summarize(row, 0, "webkit", "C", "initial-wait", 275)["passed"]

        self.assertTrue(passes(checks))
        for i in range(len(checks)):
            self.assertFalse(passes(checks[:i] + checks[i + 1 :]))
        self.assertFalse(passes(checks[::-1]))

    def test_retirement_does_not_prove_same_epoch(self):
        prefix = ["FE4.temporary.open", "W09-209", "W09-211", "W09-098"]
        for case, mark in (("ranks-retired", "INT.ranks.retired"), ("ranks-temporary", "W09-212")):
            for result in ("INT.ranks.retired", "W09-212", "W09-212.blocked"):
                self.assertEqual(order_result(case, prefix + [result, SCOPE]), mark == result)
            self.assertFalse(order_result(case, prefix + [mark]))
        for group, names in (("A", ["ranks-retired"]), ("D", ["ranks-retired", "ranks-temporary"])):
            with self.assertRaisesRegex(ValueError, "Separate"):
                install_order(Path("."), names, group)

    def test_wire_and_check_are_both_required(self):
        ids = ["FE4.receipt.start", SCOPE]
        for i in range(226, 239):
            ids.extend([f"FE4.receipt.wire.W09-{i}", f"W09-{i}"])
        self.assertTrue(order_result("ranks-receipt", ids))
        for mark in ids:
            self.assertFalse(order_result("ranks-receipt", [v for v in ids if v != mark]))
        self.assertTrue(
            order_result(
                "ranks-receipt", ["FE4.receipt.start", "FE4.receipt.held", "W09-014", "W09-240", SCOPE]
            )
        )

    def test_slots_and_two_targets(self):
        ids = ["FE4.slots.initial", "FE4.slots.pins", "FE4.slots.pointer", SCOPE]
        self.assertTrue(order_result("ranks-slots", ids))
        self.assertFalse(order_result("ranks-slots", ids + ["W09-201"]))
        ids = (
            ["FE4.rank.open"] * 2
            + [f"W09-{n}" for n in (241, 243, 242, 248, 245, 239, 127, 254)]
            + [SCOPE] * 2
        )
        self.assertTrue(order_result("ranks-session", ids))
        self.assertFalse(order_result("ranks-session", ids[:-1]))
        self.assertFalse(order_result("ranks-session", ids + ["W09-241.gap"]))

    def test_review_changed_upstream_before_writing(self):
        with TemporaryDirectory() as root:
            p = Path(root, "scripts/frontend_acceptance/session_order_pair.py")
            p.parent.mkdir(parents=True)
            p.write_text("new program")
            with self.assertRaisesRegex(ValueError, "Review new"):
                install_order(Path(root), ["ranks-session"], "D")
            self.assertEqual(p.read_text(), "new program")

    def test_annotated_gesture_still_needs_final_success(self):
        ids = (
            ["FE4.rank.open"] * 2
            + [f"W09-{n}" for n in (241, 243, 242, 248, 245, 239, 127, 254)]
            + [SCOPE] * 2
        )
        mark = "INT.ranks.last.200.1023.1023.1023"
        self.assertFalse(order_result("ranks-gesture", ids))
        self.assertTrue(order_result("ranks-gesture", ids + [mark]))
        self.assertFalse(order_result("ranks-gesture", [k for k in ids if k != "W09-241"] + [mark]))
        with self.assertRaisesRegex(ValueError, "separate"):
            install_order(Path("."), ["clients", "ranks-gesture", "ranks-session"], "C")

    def test_associated_reads_are_a_different_observation(self):
        common = (
            ["FE4.rank.open"] * 2
            + [f"W09-{n}" for n in (243, 242, 248, 245, 239, 127, 254)]
            + ["INT.ranks.box.2.3.2.-48", "INT.ranks.last.200.0213.0213.0213"]
            + [SCOPE] * 2
        )
        observed = ["INT.ranks.confirmed", "INT.ranks.revision.1-1.2-2.3-2.3-2.1"]
        self.assertTrue(order_result("ranks-confirm", common + observed))
        self.assertFalse(order_result("ranks-sync", common + observed))
        self.assertFalse(order_result("ranks-confirm", common + ["W09-241", observed[1]]))
        self.assertFalse(
            order_result("ranks-confirm", common + [observed[0], "INT.ranks.revision.1-1.2-2.2-1.3-2.0"])
        )
