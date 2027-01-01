"""Send a chosen prompt after changing the viewport or cancelling a drag.

Run --case list|reading|drag|restore. Restore checks an independent device read without sending.
"""

from delivery_pair import FIRST, Delivery
from task_fixture_pair import run_cases

CASES = ("list", "reading", "drag", "restore")


class Surface(Delivery):
    def __init__(self, home, case):
        super().__init__(home)
        self.send = case != "restore"

    def verify(self, mode):
        self.verify_delivery([("turn/start", FIRST)] if self.send else [], running=self.send)


if __name__ == "__main__":
    run_cases(Surface, "prompt_surface_pair.mjs", __doc__, CASES)
