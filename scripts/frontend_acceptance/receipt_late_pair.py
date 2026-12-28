"""Deliver a genuinely committed, synthetic review after the real 12-second deadline."""

from receipt_history_pair import UnknownReceipt
from single_target import run_single

if __name__ == "__main__":
    run_single(UnknownReceipt, "receipt_late_pair.mjs", __doc__)
