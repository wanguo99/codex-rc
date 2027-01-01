"""A refused first message, an explicit retry, and native changes during retry.

Use --case pointer|enter|replaced|updated. The temporary question is never answered.
"""

from delivery_pair import FIRST
from delivery_turn_pair import NativeShifts
from rust_fixture import question
from task_fixture_pair import run_cases

CASES = ("pointer", "enter", "replaced", "updated")


class Rejected(NativeShifts):
    def __init__(self, home, variant):
        super().__init__(home)
        self.retry = variant in ("pointer", "enter")
        self.order = ["arrive", "retire"] + ([] if self.retry else [variant])

    async def stage(self, action):
        assert not self.responses and not self.calls("turn/start") and not self.calls("turn/steer")
        assert action == self.order[len(self.steps)]
        self.steps.append(action)
        if action == "arrive":
            self.pending = question()
            await self.broadcast(self.pending)
        elif action == "retire":
            await self.resolve()
        else:
            await self.begin(action)
            if action == "updated":
                await self.finish()

    def verify(self, mode):
        assert not self.errors and self.steps == self.order and self.pending is None
        self.verify_delivery(
            [("turn/start", FIRST)] if self.retry else [], running=self.order[-1] != "updated"
        )


if __name__ == "__main__":
    run_cases(Rejected, "delivery_retry_pair.mjs", __doc__, CASES)
