"""Positive receipt tests cannot count a legacy rejection, missing native check or wrong gesture."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from current_receipts import check_writes, select_writes

SCOPE = "FE3.account.scope"


class Receipt(unittest.TestCase):
    def test_batch_and_partial_reads(self):
        active = [f"W21-{n}" for n in (138, 100, 141, 142, 143, 144, 104, 145)] + [SCOPE]
        self.assertTrue(check_writes("writes-batch", active, []))
        for removed in active:
            self.assertFalse(check_writes("writes-batch", [n for n in active if n != removed], []))
        self.assertFalse(check_writes("writes-batch", ["FE4.Rust.batch.receipt.blocked", SCOPE], []))

    def test_file_results_and_interruption(self):
        ids = [f"W16-{n}" for n in (203, 204, 205, 206, 215)] + [SCOPE]
        self.assertTrue(check_writes("writes-malformed", ids, []))
        self.assertFalse(check_writes("writes-malformed", ids[1:], []))
        self.assertFalse(check_writes("writes-malformed", ids + ["FE6.Rust.upload.blocked"], []))

    def test_serial_requires_control_and_gesture(self):
        for label, mode in (("W17-218", "mouse"), ("W17-219", "touch")):
            ids = [label, SCOPE]
            checks = [dict(id=label, input=mode)]
            self.assertTrue(check_writes("writes-button", ids, checks))
            self.assertFalse(check_writes("writes-serial-button", ids, checks))
            self.assertTrue(check_writes("writes-serial-button", ["INT.upload.serial", *ids], checks))
            self.assertFalse(check_writes("writes-button", ids, [dict(id=label, input="other")]))
            self.assertFalse(check_writes("writes-serial-enter", ["INT.upload.serial", *ids], checks))
        self.assertTrue(check_writes("writes-serial-enter", ["INT.upload.serial", "W17-220", SCOPE], []))

    def test_changed_sources_and_mixed_copies(self):
        with TemporaryDirectory() as name:
            path = Path(name, "scripts/frontend_acceptance/upload_receipt_pair.py")
            path.parent.mkdir(parents=True)
            path.write_text("unknown")
            with self.assertRaisesRegex(ValueError, "independent"):
                select_writes(Path(name), ["writes-button", "writes-serial-button"], "C")
            with self.assertRaisesRegex(ValueError, "new receipt"):
                select_writes(Path(name), ["writes-enter"], "D")
            self.assertEqual(path.read_text(), "unknown")
