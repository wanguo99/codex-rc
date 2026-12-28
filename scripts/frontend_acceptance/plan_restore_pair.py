"""Synthetic native release, cold history and subsequent peer reattachment."""

from plan_fixture import PlanTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single


class RestoreTarget(PlanTarget):
    sequence = ("stages", "release", "return")

    async def advance(self, step):
        if step == "stages":
            await self.emit(
                "turn/plan/updated",
                turnId=TURN,
                plan=[
                    {"step": "retain checked history", "status": "completed"},
                    {"step": "never treat this as active", "status": "inProgress"},
                ],
            )
            await self.append(" ready")
        elif step == "release":
            self.running = False
            self.loaded.clear()
            self.after = len(self.frames)
            await self.emit("thread/status/changed", status={"type": "notLoaded"})
        else:
            self.before = len(self.frames)
            self.loaded.add(ACTIVE)
            await self.emit("thread/started", thread=self.meta(ACTIVE))

    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE} and not self.calls("thread/goal/get")
        assert not any(f.get("method") == "thread/resume" for f in self.frames[self.after : self.before])


if __name__ == "__main__":
    run_single(RestoreTarget, "plan_restore_pair.mjs", __doc__)
