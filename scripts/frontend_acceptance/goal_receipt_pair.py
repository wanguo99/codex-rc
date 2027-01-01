"""Verify a lost goal receipt and genuine optimistic-concurrency refusal without replay."""

from single_target import run_single
from task_fixture_pair import GoalTarget, update


class Receipts(GoalTarget):
    verified = 0

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get" and self.goal:
            self.verified += 1
            if self.verified == 2:
                # Another client edited during the same timestamp.
                self.goal = {**self.goal, "objective": "合成替代目标"}
            if self.verified == 4:
                self.goal = {**self.goal, "status": "active", "updatedAt": 102}
                self.clock = 102
        if method == "thread/queue/list":
            return {"data": [{"id": "pending"}]}
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(
            backend, [update(status="paused", objective="合成核对目标"), update(status="paused")]
        )
        if backend == "python" or self.require_goals:
            assert len(self.calls("thread/queue/list")) == 2
            assert self.goal["status"] == "paused" and self.goal["objective"] == "合成替代目标"


if __name__ == "__main__":
    run_single(Receipts, "goal_receipt_pair.mjs", __doc__)
