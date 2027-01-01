"""Count every real native goal read under controlled browser delivery and focus changes."""

from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import TaskTarget


class Quiet(TaskTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            count = len(self.calls(method))
            self.goal = {
                "threadId": ACTIVE,
                "status": "paused" if count <= 2 else "active",
                "objective": "合成统计目标",
                "createdAt": 80,
                "updatedAt": 100 if count <= 2 else 101,
                "tokensUsed": 100 + count,
                "timeUsedSeconds": count,
            }
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(backend)
        if backend == "python" or self.require_goals:
            assert len(self.calls("thread/goal/get")) == 13 and self.goal["tokensUsed"] == 113


if __name__ == "__main__":
    run_single(Quiet, "goal_quiet_pair.mjs", __doc__)
