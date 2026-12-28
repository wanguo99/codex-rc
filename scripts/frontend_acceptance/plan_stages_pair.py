"""Two live stage groups through native events and H088. No native writes."""

from plan_fixture import PlanTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single

STATES = ("completed", "pending", "inProgress", "completed", "pending")


class StageTarget(PlanTarget):
    sequence = ("earlier", "next", "current", "later")

    def __init__(self, home):
        super().__init__(home)
        self.turn = TURN

    async def advance(self, step):
        if step in ("next", "later"):
            await self.emit("turn/completed", turn={"id": self.turn, "status": "completed"})
            self.turn = "synthetic-" + step
            await self.emit("turn/started", turn={"id": self.turn, "status": "inProgress", "items": []})
        else:
            await self.emit(
                "turn/plan/updated",
                turnId=self.turn,
                plan=[{"step": f"{step} phase {i}", "status": status} for i, status in enumerate(STATES, 1)],
            )
        self.text += " " + step
        await self.emit("item/agentMessage/delta", turnId=self.turn, itemId="answer", delta=" " + step)

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if params.get("threadId") == ACTIVE and method == "thread/turns/list":
            result["data"][0]["id"] = self.turn
        if params.get("threadId") == ACTIVE and method == "thread/items/list":
            result["data"][0]["turnId"] = self.turn
        return result

    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE} and not self.calls("thread/goal/get")


if __name__ == "__main__":
    run_single(StageTarget, "plan_stages_pair.mjs", __doc__)
