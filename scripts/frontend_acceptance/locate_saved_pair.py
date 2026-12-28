"""Read-only restore from a cold second page or explicit archive. Never resume either."""

from catalog_pair import CatalogTarget, LAST
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_access_pair import ARCHIVED


class History(CatalogTarget):
    def __init__(self, root):
        super().__init__(root, "alpha")

    def meta(self, thread):
        data = super().meta(thread)
        if thread == ARCHIVED:
            data.update(name="alpha archived", status={"type": "notLoaded"})
        return data

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            if params["archived"]:
                wanted = params.get("includedThreadIds", [ARCHIVED])
                return {"data": [self.meta(ARCHIVED)] if ARCHIVED in wanted else []}
            if query := params.get("searchTerm"):
                return {"data": [self.meta(LAST)] if query == LAST else []}
        if method in ("thread/items/list", "thread/turns/list") and params["threadId"] in (
            SAVED,
            LAST,
            ARCHIVED,
        ):
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        self.verify_reads()
        assert not self.responses and self.saved == {ACTIVE, SAVED, LAST}
        pages = self.calls("thread/list")
        assert all(p["currentAccountOnly"] for p in pages)
        assert any(p["archived"] for p in pages) == (mode == "python")
        assert any(
            p.get("includedThreadIds") == [LAST] if mode == "python" else p.get("searchTerm") == LAST
            for p in pages
        )
        assert not any(
            self.calls(m) for m in ["thread/start", "thread/archive", "thread/name/set", "thread/delete"]
        )


if __name__ == "__main__":
    run_single(History, "locate_saved_pair.mjs", __doc__)
