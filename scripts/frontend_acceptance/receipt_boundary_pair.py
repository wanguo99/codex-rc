"""Isolated unknown receipts and controlled responses to list, exact and review calls.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/receipt_boundary_pair.py
Repeat with --case fields|confirmed|rejected|badge-confirmed|badge-rejected and the usual service flags.
"""

from delivery_pair import FIRST
from receipt_history_pair import UnknownReceipt
from task_fixture_pair import run_cases

CASES = ("fields", "confirmed", "rejected", "badge-confirmed", "badge-rejected")


class Receipts(UnknownReceipt):
    def __init__(self, root, case):
        super().__init__(root)
        self.count = 7 if case == "fields" else 1

    def verify(self, mode):
        self.verify_delivery([("turn/start", FIRST)] * self.count, running=False)


if __name__ == "__main__":
    run_cases(Receipts, "receipt_boundary_pair.mjs", __doc__, CASES)
