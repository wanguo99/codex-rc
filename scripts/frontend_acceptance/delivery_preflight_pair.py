"""Check in-flight send qualification against a synthetic target and Web accounts.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/delivery_preflight_pair.py
Repeat with --case current|unknown|controlled, --narrow, or --rust-binary PATH.
"""

from delivery_pair import FIRST, Delivery
from receipt_history_pair import UnknownReceipt
from task_fixture_pair import run_cases


class Qualification(Delivery):
    def __init__(self, home, active):
        super().__init__(home)
        self.active = active

    def verify(self, mode):
        self.verify_delivery([("turn/start", FIRST)] if self.active else [], running=self.active)


def factory(root, case):
    if case == "unknown":
        return UnknownReceipt(root)
    return Qualification(root, case == "current")


if __name__ == "__main__":
    run_cases(factory, "delivery_preflight_pair.mjs", __doc__, ("current", "unknown", "controlled"))
