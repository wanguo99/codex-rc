"""Feed ordered native goal notices and turn changes over the disposable SSH fixture."""

from plan_modes_pair import ModeTarget, native
from rust_fixture import ACTIVE, TURN
from single_target import run_single
from task_fixture_pair import THREAD

NEXT = "synthetic-next"


class Events(ModeTarget):
    sequence = ("replace-turn", "end-turn", "double", "counters", "priority", "stale")

    def __init__(self, home):
        super().__init__(home)
        self.running = True
        self.turn = TURN
        self.goal = {
            **THREAD,
            "objective": "合成原目标",
            "status": "active",
            "createdAt": 80,
            "updatedAt": 100,
            "tokensUsed": 11,
            "timeUsedSeconds": 5,
        }

    async def advance(self, step):
        if step == "replace-turn":
            self.turn = NEXT
            self.goal.update(tokensUsed=21)
            await self.emit("turn/started", turn={"id": NEXT, "status": "inProgress", "items": []})
        elif step == "end-turn":
            self.running = False
            self.goal.update(tokensUsed=31)
            await self.emit("turn/completed", turn={"id": NEXT, "status": "completed", "items": []})
            await self.emit("thread/status/changed", status={"type": "idle"})
        elif step == "counters":
            # Adopt both counters from the notice but retain the older write guard from /get.
            notice = {**self.goal, "tokensUsed": 51, "timeUsedSeconds": 13, "updatedAt": 103}
            await self.emit("thread/goal/updated", goal=notice)
        else:
            for n in {"double": (1, 2), "priority": (4,), "stale": (6,)}[step]:
                self.goal.update(objective=f"合成修订{n}", tokensUsed=21 + n * 10, updatedAt=100 + n)
                await self.emit("thread/goal/updated", goal=self.goal)

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            if len(self.calls(method)) == 7:
                self.goal.update(tokensUsed=71)
            return {"goal": self.goal}
        data = await super().rpc(ws, method, params)
        if method == "initialize":
            data.update(userAgent="synthetic/0.180.0", codexHome="/synthetic/.codex")
        if method == "thread/resume":
            data.update(model="fixture", reasoningEffort="high", collaborationMode=native("default"))
        if method == "thread/turns/list" and params["threadId"] == ACTIVE:
            data["data"][0]["id"] = self.turn
        return data

    def verify(self, backend):
        if backend == "rust":
            self.sequence = ()
        self.verify_reads()
        assert self.loaded == {ACTIVE}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.calls("thread/goal/get") == [THREAD] * (8 if backend == "python" else 0)
        if backend == "python":
            assert not self.running and self.goal["tokensUsed"] == 81


if __name__ == "__main__":
    run_single(Events, "goal_events_pair.mjs", __doc__)
