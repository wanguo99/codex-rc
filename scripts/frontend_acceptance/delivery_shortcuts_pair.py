"""Keyboard submission against an isolated synthetic service and App Server.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/delivery_shortcuts_pair.py
Repeat with --case enter|control|meta|alt, --narrow, or --rust-binary PATH with the same frontend.
"""

from delivery_pair import FIRST, Delivery
from task_fixture_pair import run_cases

CASES = ("enter", "control", "meta", "alt")


class ShortcutDelivery(Delivery):
    def __init__(self, home, _case):
        super().__init__(home)

    async def reply(self, ws, method, params):
        value = await super().reply(ws, method, params)
        if method == "thread/items/list" and params.get("turnId"):
            value["data"] = [row for row in value["data"] if row["turnId"] == params["turnId"]]
        return value

    def verify(self, _mode):
        self.verify_delivery([("turn/start", FIRST), ("turn/steer", "paired peer")], running=True)


if __name__ == "__main__":
    run_cases(ShortcutDelivery, "delivery_shortcuts_pair.mjs", __doc__, CASES)
