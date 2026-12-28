"""Read task sections through their own controls without any native writes."""

from uuid import uuid4
from plan_fixture import PlanTarget
from rust_fixture import ACTIVE, metadata
from single_target import run_single

CHILD = str(uuid4())


class Sections(PlanTarget):
    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.listed = False

    async def advance(self, step):
        if step == "spawn":
            self.listed = True

    async def rpc(self, ws, method, params):
        if method == "thread/list" and "ancestorThreadId" in params:
            self.sequence = ("spawn",)
            if not self.listed:
                return {"data": []}
            item = metadata(CHILD)
            item.update(
                source={"subAgent": {"thread_spawn": {"parent_thread_id": ACTIVE, "depth": 1}}},
                status={"type": "active", "activeFlags": []},
                agentNickname="合成新增子项",
            )
            return {"data": [item], "nextCursor": "next-children"}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE}
        requests = [p for p in self.calls("thread/list") if "ancestorThreadId" in p]
        assert not any(p.get("threadId") == CHILD for p in self.calls("thread/turns/list"))
        if mode == "rust":
            assert not self.listed and not requests
        else:
            assert self.listed and len(requests) in (3, 7)
            assert all(
                p["ancestorThreadId"] == ACTIVE
                and not p.get("cursor")
                and "subAgentThreadSpawn" in p["sourceKinds"]
                for p in requests
            )


if __name__ == "__main__":
    run_single(Sections, "task_sections_pair.mjs", __doc__)
