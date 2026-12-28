"""Check Plan exit while a reattached thread's ordinary catalog is behind its control."""

from goal_reentry_pair import Reentry
from goal_switch_pair import Switch
from plan_modes_pair import native
from rust_fixture import ACTIVE
from task_fixture_pair import THREAD, run_cases


class Guard(Switch):
    sequence = ("drop-preview", "restore-preview", "goal")

    def __init__(self, home, case):
        super().__init__(home)

    async def advance(self, step):
        if step == "goal":
            await super().advance(step)
        else:
            await Reentry.advance(self, step)

    def verify(self, backend):
        if backend == "rust":
            return super().verify(backend)
        self.verify_reads({"thread/settings/update"})
        assert self.loaded == {ACTIVE} and self.mode == "default"
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert len(self.calls("thread/resume")) == 2
        assert not any(f.get("method") in ("thread/resume", "thread/goal/get") for f in self.cold)
        assert self.calls("thread/settings/update") == [{**THREAD, "collaborationMode": native("default")}]
        assert self.calls("thread/goal/get") == [THREAD] * 5


if __name__ == "__main__":
    run_cases(Guard, "goal_return_guard_pair.mjs", __doc__, ("early", "synced"))
