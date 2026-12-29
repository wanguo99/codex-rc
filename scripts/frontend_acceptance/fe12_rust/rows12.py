"""Exercise the order selector and cancellation on synthetic live stages."""

from plan_modes_pair import ModeTarget
from plan_stages_pair import StageTarget
from single_target import run_single


class Rows(StageTarget, ModeTarget):
    sequence = ("default", "earlier", "plan", "default", "next", "current")

    def __init__(self, home):
        super().__init__(home)
        self.running = True

    async def advance(self, step):
        if step in {"plan", "default"}:
            return await self.announce(step)
        return await super().advance(step)


run_single(Rows, "fe12_rows_pair.mjs", __doc__)
