"""Pair drafts with real native readbacks and explicit client-side delivery faults."""

from goal_plan_pair import PlanGoal
from rust_fixture import ACTIVE
from task_fixture_pair import run_cases


class Draft(PlanGoal):
    def __init__(self, root, case):
        super().__init__(root, "default")
        self.case = case

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            count = len(self.calls(method))
            if (self.case == "recovery" and count == 6) or (self.case == "unchanged" and count == 2):
                self.goal = {
                    "threadId": ACTIVE,
                    "objective": "合成已有目标",
                    "updatedAt": 155,
                    "status": "paused",
                }
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(backend)
        if backend == "python":
            assert len(self.calls("thread/goal/get")) == {"recovery": 10, "unchanged": 2}.get(self.case, 3)
            assert bool(self.goal) == (self.case in ("recovery", "unchanged"))


if __name__ == "__main__":
    run_cases(
        Draft, "goal_draft_pair.mjs", __doc__, ("recovery", "unchanged", "denied", "scope", "malformed")
    )
