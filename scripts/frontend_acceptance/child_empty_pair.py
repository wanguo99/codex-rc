"""Check an authorized failed child with no turns, then remove its parent relationship."""

from plan_child_pair import CHILD, ChildTarget
from rust_fixture import ACTIVE
from single_target import run_single


class EmptyChild(ChildTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/turns/list" and params.get("threadId") == CHILD:
            return {"data": []}
        value = await super().rpc(ws, method, params)
        if method == "thread/list" and "ancestorThreadId" in params:
            self.sequence = ("retire",)
        return value

    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE}
        listings = [p for p in self.calls("thread/list") if "ancestorThreadId" in p]
        pages = [p for p in self.calls("thread/turns/list") if p.get("threadId") == CHILD]
        assert not any(p["threadId"] == CHILD for p in self.calls("thread/items/list"))
        if mode == "rust":
            assert not listings and not pages
            return
        assert not self.visible and len(listings) == 3
        assert all(p["ancestorThreadId"] == ACTIVE for p in listings)
        assert len(pages) == 1 and not pages[0].get("cursor")


if __name__ == "__main__":
    run_single(EmptyChild, "child_empty_pair.mjs", __doc__)
