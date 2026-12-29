"""Diagnostics and explicit archive on an isolated SSH fixture with synthetic history."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class ArchiveTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.archived = set()

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            assert params["currentAccountOnly"]
            if "ancestorThreadId" in params or "attachedToThreadId" in params:
                return {"data": []}
            if params["archived"]:
                wanted = params.get("includedThreadIds", sorted(self.archived))
                return {"data": [self.meta(tid) for tid in wanted if tid in self.archived][: params["limit"]]}
        if method == "thread/archive":
            assert params == {"threadId": SAVED}
            self.saved.remove(SAVED)
            self.archived.add(SAVED)
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        current = mode == "python" or require_current
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE}
        assert self.archived == ({SAVED} if current else set())
        assert self.saved == {ACTIVE, SAVED} - self.archived
        assert len(self.calls("thread/archive")) == len(self.archived)
        assert not any(q["threadId"] == SAVED for q in self.calls("thread/resume"))
        assert all(
            not frame.get("method", "").startswith("turn/")
            and frame.get("method") not in {"thread/start", "thread/delete", "thread/unarchive"}
            for frame in self.frames
        )


if __name__ == "__main__":
    run_single(ArchiveTarget, "batch_pair.mjs", __doc__)
