"""Check the real service boundary for W19-008 without manufacturing an idle proposal."""

from plan_fixture import PlanTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single


class PendingTarget(PlanTarget):
    sequence = ("fragment", "status", "ended")

    async def advance(self, step):
        if step == "fragment":
            await self.emit("item/plan/delta", turnId=TURN, itemId="synthetic-plan", delta="preview only")
            await self.append(" fragment")
        elif step == "status":
            self.running = False
            await self.emit("thread/status/changed", status={"type": "idle"})
            await self.append(" status")
        else:
            await self.emit("turn/completed", turn={"id": TURN, "status": "completed", "items": []})
            await self.emit("thread/status/changed", status={"type": "idle"})

    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE} and not self.running and not self.calls("thread/goal/get")


if __name__ == "__main__":
    run_single(PendingTarget, "plan_pending_pair.mjs", __doc__)
