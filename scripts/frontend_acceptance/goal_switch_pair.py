"""Confirm the real Plan exit, then observe a peer goal before the follow-up preflight."""

from goal_reentry_pair import Reentry
from plan_modes_pair import native
from single_target import run_single
from task_fixture_pair import THREAD


class Switch(Reentry):
    sequence = ("goal",)

    async def advance(self, step):
        assert step == "goal" and self.mode == "default"
        self.goal = {
            **THREAD,
            "objective": "合成新目标",
            "status": "paused",
            "createdAt": 80,
            "updatedAt": 100,
        }
        await self.emit("thread/goal/updated", goal=self.goal)

    def verify(self, backend):
        if backend == "rust" and not self.require_goals:
            self.sequence = ()
        self.verify_reads({"thread/settings/update"})
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        changed = [{**THREAD, "collaborationMode": native("default")}]
        assert self.calls("thread/settings/update") == (
            changed if backend == "python" or self.require_goals else []
        )
        assert self.calls("thread/goal/get") == [THREAD] * (
            2 if backend == "python" or self.require_goals else 0
        )


if __name__ == "__main__":
    run_single(Switch, "goal_switch_pair.mjs", __doc__)
