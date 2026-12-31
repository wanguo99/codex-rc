"""Project a saved thread beyond page one; require explicit resume. PYTHONPATH=backend:scripts:tests."""

from uuid import UUID

from plan_settings_pair import Config
from rust_fixture import ACTIVE, SAVED
from task_fixture_pair import THREAD, run_cases

# Refreshes may retain more than one historical page. Ordinary pages
# must not accidentally include the selected target before the exact lookup.
PAGES = [SAVED, *(str(UUID(int=i)) for i in range(1, 90)), ACTIVE]


class Return(Config):
    require_config = True
    config_goal_reads = 2

    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        self.present = True
        self.searches = 0
        self.front = 0
        self.resumed = False

    def meta(self, thread):
        return {**super().meta(thread), "path": "/synthetic/session"}

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            subset = params.get("includedThreadIds")
            if (
                not subset
                and params.get("useStateDbOnly")
                and params.get("limit") == 30
                and not params.get("archived")
            ):
                offset = int(params.get("cursor") or 0)
                if not offset:
                    self.front += 1
                end = offset + 30
                return {
                    "data": [self.meta(t) for t in PAGES[offset:end]],
                    "nextCursor": str(end) if end < len(PAGES) else None,
                }
            if not self.present and subset == [ACTIVE] and params.get("limit") == 30:
                self.searches += 1
        if method == "thread/unsubscribe":
            self.present = False
            self.loaded.clear()
            await self.emit("thread/status/changed", status={"type": "notLoaded"})
            return {"status": "unsubscribed"}
        if method == "thread/resume" and not self.present:
            self.present = True
            self.resumed = True
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_config(backend, extra=[("thread/unsubscribe", THREAD)])
        # The release preview and explicit confirmation each check this goal.
        # verify_config also checks every parameter and rejects any other mutation.
        attach, inspect, release = "thread/resume", "thread/goal/get", "thread/unsubscribe"
        trace = [f.get("method") for f in self.frames if f.get("method") in (attach, inspect, release)]
        assert trace == [attach, inspect, inspect, release, attach], trace
        assert self.front >= 1 and self.resumed and self.present
        assert self.searches >= (2 if self.case == "retry" else 1)
        assert not self.writers and self.calls("thread/queue/list")


if __name__ == "__main__":
    run_cases(Return, "plan_return_pair.mjs", __doc__, ("immediate", "retry"), active_catalog=True)
