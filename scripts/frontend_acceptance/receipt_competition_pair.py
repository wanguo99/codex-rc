"""Check one synthetic unknown message and a concurrent, already reviewed receipt.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/receipt_competition_pair.py
Repeat with --narrow or --rust-binary PATH built with exactly the same frontend/dist.
"""

from receipt_history_pair import UnknownReceipt
from single_target import run_single

if __name__ == "__main__":
    run_single(UnknownReceipt, "receipt_competition_pair.mjs", __doc__)
