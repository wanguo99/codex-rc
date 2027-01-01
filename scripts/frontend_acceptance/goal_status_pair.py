"""Read a series of native goal statuses, never issuing goal operations."""

from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import TaskTarget

STATUSES = ("blocked", "complete", "usageLimited", "budgetLimited", None, "future", "active")


class Status(TaskTarget):
    def meta(self, thread):
        meta = super().meta(thread)
        if thread == ACTIVE:
            meta["status"] = {"type": "systemError"}
        return meta

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            n = len(self.calls(method))
            status = STATUSES[n - 1]
            self.goal = {
                "threadId": ACTIVE,
                "objective": "合成目标 " + str(n),
                "createdAt": 80,
                "updatedAt": 100 + n,
            }
            if status is not None:
                self.goal["status"] = status
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(backend)
        if backend == "python":
            assert len(self.calls("thread/goal/get")) == len(STATUSES)


if __name__ == "__main__":
    run_single(Status, "goal_status_pair.mjs", __doc__)
