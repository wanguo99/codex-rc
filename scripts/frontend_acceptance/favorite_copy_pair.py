"""Check clipboard acknowledgement for a synthetic active row and a read-only archive."""

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from transcript_pair import ReaderTarget

ARCHIVE = "10000000-0000-4000-8000-000000000025"


class FavoriteTarget(ReaderTarget):
    def meta(self, thread):
        row = super().meta(thread)
        if thread == ARCHIVE:
            row.update(name="alpha archive")
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("archived"):
            selected = ARCHIVE in params.get("includedThreadIds", [ARCHIVE])
            return {"data": [self.meta(ARCHIVE)] if selected else []}
        if method == "thread/items/list" and params["threadId"] == ARCHIVE:
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        calls = self.calls("thread/list")
        assert all(p.get("currentAccountOnly") for p in calls)
        assert any(p.get("archived") for p in calls) == (mode == "python")
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        for frame in self.frames:
            method = frame.get("method", "")
            assert not method.startswith("turn/")
            assert method not in {
                "thread/start",
                "thread/delete",
                "thread/archive",
                "thread/unarchive",
                "thread/name/set",
            }


if __name__ == "__main__":
    run_single(FavoriteTarget, "favorite_copy_pair.mjs", __doc__)
