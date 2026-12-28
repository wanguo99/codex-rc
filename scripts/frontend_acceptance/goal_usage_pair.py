"""Recheck a real goal after a controlled delivery failure and foreground transition."""

from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import TaskTarget


class Usage(TaskTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            count = len(self.calls(method))
            initial = count < 3
            self.goal = {
                "threadId": ACTIVE,
                "status": "active",
                "objective": "合成初始目标" if initial else "合成刷新目标",
                "createdAt": 80,
                "updatedAt": 100 if initial else 101,
                "tokensUsed": 31 if initial else 57 if count == 3 else 81,
                "timeUsedSeconds": 5,
            }
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(backend)
        if backend == "python" or self.require_goals:
            assert len(self.calls("thread/goal/get")) == 5 and self.goal["tokensUsed"] == 81


if __name__ == "__main__":
    run_single(Usage, "goal_usage_pair.mjs", __doc__)
