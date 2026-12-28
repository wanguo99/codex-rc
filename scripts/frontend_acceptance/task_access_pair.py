"""Read-only task entry points across one attached, one cold and one archived thread."""

from uuid import uuid4
from single_target import run_single
from task_fixture_pair import TaskTarget

ARCHIVED = str(uuid4())


class Entries(TaskTarget):
    def meta(self, thread):
        meta = super().meta(thread)
        if thread == ARCHIVED:
            meta.update(name="alpha archived", status={"type": "notLoaded"})
        return meta

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params["archived"]:
            assert params["currentAccountOnly"]
            items = [self.meta(ARCHIVED)] if ARCHIVED in params.get("includedThreadIds", [ARCHIVED]) else []
            return {"data": items}
        if method == "thread/items/list" and params["threadId"] == ARCHIVED:
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(backend)
        assert any(p["archived"] for p in self.calls("thread/list")) == (backend == "python")
        assert not self.calls("thread/goal/get")
        assert not any("ancestorThreadId" in p for p in self.calls("thread/list"))


if __name__ == "__main__":
    run_single(Entries, "task_access_pair.mjs", __doc__)
