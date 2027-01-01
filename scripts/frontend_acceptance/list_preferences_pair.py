"""Exercise personal and scoped session preferences against a disposable loopback SSH peer."""

from uuid import uuid4

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

ARCHIVED = str(uuid4())


class PreferencesTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")

    def meta(self, thread):
        row = super().meta(thread)
        if thread == ARCHIVED:
            row["name"] = "alpha archived"
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("archived"):
            wanted = params.get("includedThreadIds", [ARCHIVED])
            return {"data": [self.meta(ARCHIVED)] if ARCHIVED in wanted else []}
        if method == "thread/items/list" and params.get("threadId") != ACTIVE:
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_archive=False):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        archived = [q for q in self.calls("thread/list") if q["archived"]]
        assert bool(archived) == (mode == "python" or require_archive)
        read_only = {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
            "thread/unsubscribe",
        }
        assert not self.responses and not {frame.get("method") for frame in self.frames} - read_only


if __name__ == "__main__":
    run_single(PreferencesTarget, "list_preferences_pair.mjs", __doc__)
