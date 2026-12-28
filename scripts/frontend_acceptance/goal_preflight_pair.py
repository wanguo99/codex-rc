"""Interleave genuine plan, active-turn and goal changes with read-only preflight."""

from goal_events_pair import Events
from single_target import run_single
from task_fixture_pair import THREAD


class Preflight(Events):
    sequence = ("plan", "resume", "busy", "idle", "changed")

    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.goal.update(status="paused")

    async def advance(self, step):
        if step == "plan":
            await self.announce("plan")
        elif step == "resume":
            await self.announce("default")
            self.goal.update(status="active", objective="合成已恢复", updatedAt=101)
            await self.emit("thread/goal/updated", goal=self.goal)
        elif step == "busy":
            self.running = True
            self.turn = "synthetic-preflight"
            await self.emit("turn/started", turn={"id": self.turn, "status": "inProgress", "items": []})
        elif step == "idle":
            self.running = False
            await self.emit("turn/completed", turn={"id": self.turn, "status": "completed", "items": []})
            await self.emit("thread/status/changed", status={"type": "idle"})
        elif step == "changed":
            self.goal.update(objective="合成已变化", updatedAt=102)
            await self.emit("thread/goal/updated", goal=self.goal)

    def verify(self, backend):
        if backend == "rust":
            self.sequence = ()
        self.verify_reads()
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.calls("thread/goal/get") == [THREAD] * (3 if backend == "python" else 0)
        if backend == "python":
            assert not self.running and self.goal["updatedAt"] == 102


if __name__ == "__main__":
    run_single(Preflight, "goal_preflight_pair.mjs", __doc__)
