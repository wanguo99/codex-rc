"""Read the same synthetic proposal again and retry its rejected goal by explicit intent."""

from goal_plan_pair import PROPOSAL, PlanGoal
from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import THREAD, update

TEXT = "\n".join(f"{i}. 合成方案步骤" for i in range(1, 65))
EDITED = "合成重试目标"


class Proposal(PlanGoal):
    def __init__(self, home):
        super().__init__(home, "paused")
        self.conflict = False

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get" and self.mode == "default" and not self.conflict:
            self.conflict = True
            return {
                "goal": {
                    **THREAD,
                    "objective": "合成临时占用",
                    "status": "active",
                    "createdAt": 80,
                    "updatedAt": 90,
                }
            }
        data = await super().rpc(ws, method, params)
        if method == "thread/resume":
            data["initialTurnsPage"]["data"][0]["items"] = [{**PROPOSAL, "text": TEXT}]
        if method == "thread/items/list" and params.get("threadId") == ACTIVE:
            data["data"][-1]["item"] = {**PROPOSAL, "text": TEXT}
        return data

    def verify(self, backend):
        self.verify_scope(
            backend,
            [
                ("thread/settings/update", {**THREAD, "collaborationMode": self.settings()}),
                update(objective=EDITED, status="paused"),
            ],
        )
        if backend == "python":
            assert self.conflict and self.mode == "default" and self.goal["objective"] == EDITED


if __name__ == "__main__":
    run_single(Proposal, "goal_proposal_pair.mjs", __doc__)
