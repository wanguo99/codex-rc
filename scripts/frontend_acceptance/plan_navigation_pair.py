"""Manual goal preview and explicit refresh against fixed synthetic reports only."""

from plan_target import PlanTarget
from rust_fixture import ACTIVE
from single_target import run_single


class NavigationTarget(PlanTarget):
    sequence = ("active", "adjusted", "release")

    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.goal = None
        self.reports = []

    async def advance(self, step):
        if step == "release":
            self.loaded.clear()
            self.after = len(self.frames)
            await self.emit("thread/status/changed", status={"type": "notLoaded"})
        else:
            self.goal = {
                "threadId": ACTIVE,
                "objective": "previous objective",
                "status": "active",
                "updatedAt": 120 if step == "active" else 150,
                "timeUsedSeconds": 7 if step == "active" else 35,
                "tokensUsed": 13 if step == "active" else 21,
            }

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            self.reports.append(self.goal and self.goal["timeUsedSeconds"])
            return {"goal": self.goal}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        self.verify_reads()
        assert not self.loaded
        assert not any(f.get("method") == "thread/resume" for f in self.frames[self.after :])
        assert self.reports == ([None, None, 7, 7, 35, 35] if mode == "python" or require_current else [])


if __name__ == "__main__":
    run_single(NavigationTarget, "plan_navigation_pair.mjs", __doc__)
