"""Inspect read-only session details. No user, task or child writes."""

from uuid import uuid4
from rust_fixture import ACTIVE, metadata
from single_target import run_single
from task_fixture_pair import TaskTarget

CHILD = str(uuid4())


class Details(TaskTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/list" and "ancestorThreadId" in params:
            child = metadata(CHILD)
            child.update(
                source={"subAgent": {"thread_spawn": {"parent_thread_id": ACTIVE, "depth": 1}}},
                status={"type": "idle"},
                agentRole="worker",
                agentNickname="合成子项",
            )
            return {"data": [child]}
        if method == "thread/goal/get":
            count = len(self.calls(method))
            self.goal = {
                "threadId": ACTIVE,
                "objective": f"合成目标 {count}",
                "status": "active",
                "tokensUsed": 13,
                "tokenBudget": 40,
                "timeUsedSeconds": 8,
                "createdAt": 10,
                "updatedAt": 10 + count,
            }
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        self.verify_scope(mode, extra_reads=("thread/unsubscribe",))
        children = [p for p in self.calls("thread/list") if "ancestorThreadId" in p]
        assert len(children) == len(self.calls("thread/goal/get"))
        assert all(
            p["ancestorThreadId"] == ACTIVE
            and p["currentAccountOnly"]
            and not p["archived"]
            and "subAgentThreadSpawn" in p["sourceKinds"]
            for p in children
        )
        assert not any(p.get("threadId") == CHILD for p in self.calls("thread/turns/list"))
        assert len(children) in ((2, 4) if mode == "python" else (0,))


if __name__ == "__main__":
    run_single(Details, "reader_details_pair.mjs", __doc__)
