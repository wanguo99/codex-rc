"""Pair touch entry with a complete proposal followed by a native pending item."""

from goal_plan_pair import PlanGoal

from single_target import run_single


class Pending(PlanGoal):
    def __init__(self, root):
        super().__init__(root, "default")
        self.notice = False

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get" and not self.notice:
            self.notice = True
            self.running = True
            await self.emit("turn/started", turn={"id": "pending-turn", "status": "inProgress", "items": []})
            await self.emit(
                "item/started", turnId="pending-turn", item={"type": "plan", "id": "pending", "text": ""}
            )
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(backend)
        assert self.notice == (backend == "python")


if __name__ == "__main__":
    run_single(Pending, "proposal_pending_pair.mjs", __doc__)
