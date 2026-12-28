"""Exit Plan and create a synthetic goal, with separate receipts for settings and goal."""

from rust_fixture import ACTIVE, TURN
from task_fixture_pair import GoalTarget, THREAD, run_cases, update

PROPOSAL = {"type": "plan", "id": "synthetic-proposal", "text": "合成方案验收目标"}
CASES = ("paused", "start", "legacy", "default")


class PlanGoal(GoalTarget):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        self.mode = "default" if case == "default" else "plan"

    async def rpc(self, ws, method, params):
        if method == "thread/settings/update":
            self.mode = "default"
            await self.emit(
                "thread/settings/updated",
                threadSettings={"model": "fixture", "effort": "high", "collaborationMode": self.settings()},
            )
            return {}
        if method == "thread/goal/set" and self.case == "start":
            turn = {"id": "seen", "items": []}
            await self.emit("turn/started", turn={**turn, "status": "inProgress"})
            await self.emit("turn/completed", turn={**turn, "status": "completed"})
            await self.emit("thread/status/changed", status={"type": "idle"})
        result = await super().rpc(ws, method, params)
        if method == "thread/resume":
            result["initialTurnsPage"] = {"data": [{"id": TURN, "status": "completed", "items": [PROPOSAL]}]}
        if method == "thread/items/list" and params.get("threadId") == ACTIVE:
            result["data"].append({"turnId": TURN, "item": PROPOSAL})
        return result

    def verify(self, backend):
        expected = []
        if self.case != "default":
            expected.append(("thread/settings/update", {**THREAD, "collaborationMode": self.settings()}))
        objective = PROPOSAL["text"]
        if self.case == "legacy":
            expected.append(update(objective=objective))
        else:
            expected.append(
                update(objective=objective, status="active" if self.case == "start" else "paused")
            )
        self.verify_scope(backend, expected)
        if backend == "python" or self.require_goals:
            assert self.mode == "default" and self.goal["objective"] == objective
            assert self.calls("thread/goal/get") and not self.calls("turn/start")
            if self.case != "default":
                assert self.calls("collaborationMode/list") == [{}]


if __name__ == "__main__":
    run_cases(PlanGoal, "goal_plan_pair.mjs", __doc__, CASES)
