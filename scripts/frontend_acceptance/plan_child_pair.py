"""H084 paging, revalidation and latest-page refresh, with a single synthetic child."""

from uuid import uuid4
from plan_target import PlanTarget
from rust_fixture import ACTIVE, metadata
from single_target import run_single

CHILD = str(uuid4())


class ChildTarget(PlanTarget):
    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.visible = True
        self.generation = 0

    async def advance(self, step):
        if step == "new":
            self.generation = 1
        elif step == "retire":
            self.visible = False

    async def rpc(self, ws, method, params):
        if method == "thread/list" and "ancestorThreadId" in params:
            self.sequence = ("new", "retire")
            if not self.visible:
                return {"data": []}
            child = metadata(CHILD)
            child.update(
                agentNickname="合成子项",
                status={"type": "systemError"},
                source={"subAgent": {"thread_spawn": {"parent_thread_id": ACTIVE, "depth": 1}}},
            )
            return {"data": [child]}
        if params.get("threadId") == CHILD:
            if method == "thread/turns/list":
                cursor = params.get("cursor")
                current = "updated" if self.generation else "older" if cursor == "history" else "latest"
                turn = {"id": current, "status": "completed", "items": [], "itemsView": "notLoaded"}
                if current == "latest":
                    turn.update(status="failed", error={"message": "synthetic failure"})
                result = {"data": [turn]}
                if current == "latest":
                    result["nextCursor"] = "history" if cursor == "overlap" else "overlap"
                return result
            if method == "thread/items/list":
                turn = params["turnId"]
                answer = {
                    "id": turn + "-answer",
                    "type": "agentMessage",
                    "text": turn + " child answer\nsecond line",
                }
                user = {
                    "id": turn + "-user",
                    "type": "userMessage",
                    "content": [{"type": "text", "text": turn + " child question"}],
                }
                return {"data": [{"turnId": turn, "item": item} for item in [answer, user]]}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        self.verify_reads()
        assert self.loaded == {ACTIVE}
        listings = [p for p in self.calls("thread/list") if "ancestorThreadId" in p]
        turns = [p for p in self.calls("thread/turns/list") if p.get("threadId") == CHILD]
        items = [p for p in self.calls("thread/items/list") if p.get("threadId") == CHILD]
        if mode == "rust" and not require_current:
            assert not listings and not turns and not items
            return
        assert not self.visible and self.generation == 1
        assert len(listings) == 6 and all(
            p["ancestorThreadId"] == ACTIVE and "subAgentThreadSpawn" in p["sourceKinds"] for p in listings
        )
        assert [p.get("cursor") for p in turns] == [None, "overlap", "history", None]
        assert all(
            p["limit"] == 1 and p["sortDirection"] == "desc" and p["itemsView"] == "notLoaded" for p in turns
        )
        assert [p["turnId"] for p in items] == ["latest", "latest", "older", "updated"]
        assert all(p["cursor"] is None and p["sortDirection"] == "desc" for p in items)


if __name__ == "__main__":
    run_single(ChildTarget, "plan_child_pair.mjs", __doc__)
