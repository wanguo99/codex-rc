"""Send only the chosen prompt while preserving an unrelated draft and attachments.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/prompt_delivery_pair.py
Repeat with --case pointer|enter|space|stale, --narrow, or --rust-binary PATH.
"""

from delivery_pair import FIRST, Delivery
from task_fixture_pair import run_cases

CASES = ("pointer", "enter", "space", "stale")


class PromptDelivery(Delivery):
    def __init__(self, root, _case):
        super().__init__(root)

    def verify(self, mode):
        self.verify_delivery([("turn/start", FIRST)], running=True)


if __name__ == "__main__":
    run_cases(PromptDelivery, "prompt_delivery_pair.mjs", __doc__, CASES)
