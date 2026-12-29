"""Release a synthetic thread between two authentic catalog pages, leaving its goal view open."""

from plan_target import PlanTarget
from single_target import run_single


class ParentTarget(PlanTarget):
    sequence = ("release",)

    def __init__(self, home):
        super().__init__(home)
        self.running = False

    async def advance(self, step):
        self.loaded.clear()
        self.after = len(self.frames)
        await self.emit("thread/status/changed", status={"type": "notLoaded"})

    def verify(self, mode, *, require_current=False):
        self.verify_reads()
        assert not self.loaded
        assert len(self.calls("thread/goal/get")) == (1 if mode == "python" or require_current else 0)
        assert not any(
            f.get("method") in ("thread/resume", "thread/goal/get") for f in self.frames[self.after :]
        )


if __name__ == "__main__":
    run_single(ParentTarget, "plan_parent_pair.mjs", __doc__)
