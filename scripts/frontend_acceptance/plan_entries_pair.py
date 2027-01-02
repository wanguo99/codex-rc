"""Plan and goal entry points using real H088 reads on a loopback-only authorized SSH fixture."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class EntryTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == SAVED:
            return {"data": []}
        if method == "thread/goal/get":
            return {"goal": None}
        if method == "collaborationMode/list":
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        goals = self.calls("thread/goal/get")
        assert bool(goals) == (mode == "python" or require_current)
        assert all(q["threadId"] == ACTIVE for q in goals)
        assert not self.responses and not self.unexpected
        assert not {f.get("method") for f in self.frames} - {
            "initialize",
            "initialized",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
            "thread/unsubscribe",
            "account/read",
            "account/rateLimits/read",
            "thread/goal/get",
            "collaborationMode/list",
        }


if __name__ == "__main__":
    run_single(EntryTarget, "plan_entries_pair.mjs", __doc__)
