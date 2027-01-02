"""Native detach and reattach with unsubmitted proposal and conflict drafts."""

from goal_plan_pair import PROPOSAL
from plan_modes_pair import ModeTarget, native
from rust_fixture import ACTIVE, TURN
from single_target import run_single
from task_fixture_pair import THREAD


class Reentry(ModeTarget):
    sequence = ("drop-preview", "restore-preview", "goal", "drop-conflict", "restore-conflict")

    def __init__(self, home):
        super().__init__(home)
        self.mode = "plan"
        self.goal = None
        self.cold = []

    async def advance(self, step):
        if step.startswith("drop-"):
            self.loaded.clear()
            self.after = len(self.frames)
            await self.emit("thread/status/changed", status={"type": "notLoaded"})
        elif step.startswith("restore-"):
            self.cold.extend(self.frames[self.after :])
            if self.goal:
                self.goal.update(objective="合成接入后目标", updatedAt=103)
            self.loaded.add(ACTIVE)
            await self.emit("thread/started", thread=self.meta(ACTIVE))
        else:
            assert self.mode == "plan"
            self.goal = {
                **THREAD,
                "status": "paused",
                "objective": "合成冲突目标",
                "createdAt": 81,
                "updatedAt": 102,
            }
            await self.emit("thread/goal/updated", goal=self.goal)

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            return {"goal": self.goal}
        data = await super().rpc(ws, method, params)
        if method == "initialize":
            data.update(userAgent="synthetic/0.180.0", codexHome="/synthetic/.codex")
        if method == "thread/resume":
            data.update(model="fixture", reasoningEffort="high", collaborationMode=native(self.mode))
            data["initialTurnsPage"] = {"data": [{"id": TURN, "status": "completed", "items": [PROPOSAL]}]}
        if method == "thread/items/list" and params.get("threadId") == ACTIVE:
            data["data"].append({"turnId": TURN, "item": PROPOSAL})
        return data

    def verify(self, backend):
        if backend == "rust":
            self.sequence = ()
        self.verify_reads()
        assert self.loaded == {ACTIVE}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert not any(f.get("method") in ("thread/resume", "thread/goal/get") for f in self.cold)
        assert self.calls("thread/goal/get") == [THREAD] * (5 if backend == "python" else 0)
        if backend == "python":
            assert self.mode == "plan" and self.goal["updatedAt"] == 103


if __name__ == "__main__":
    run_single(Reentry, "goal_reentry_pair.mjs", __doc__)
