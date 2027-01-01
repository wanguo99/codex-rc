"""Plan mode controls, explicit settings changes only, no task or goal writes."""

import sys

from plan_target import PlanTarget
from rust_fixture import ACTIVE
from single_target import run_single

MODEL = "fixture"
EFFORT = "high"


def native(mode):
    return {
        "mode": mode,
        "settings": {"model": MODEL, "reasoning_effort": EFFORT, "developer_instructions": None},
    }


class ModeTarget(PlanTarget):
    require_goals = False
    sequence = ("default",)

    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.mode = "default"

    def meta(self, thread):
        return {**super().meta(thread), "modelProvider": "fixture", "model": MODEL, "reasoningEffort": EFFORT}

    async def announce(self, mode):
        self.mode = mode
        await self.emit(
            "thread/settings/updated",
            threadSettings={"model": MODEL, "effort": EFFORT, "collaborationMode": native(mode)},
        )

    async def advance(self, step):
        await self.announce(step)

    async def rpc(self, ws, method, params):
        if method == "collaborationMode/list":
            return {"data": [{"mode": "default"}, {"mode": "plan", "reasoning_effort": "medium"}]}
        if method == "thread/settings/update":
            mode = params.get("collaborationMode", {}).get("mode")
            if mode in {"default", "plan"} and params == {
                "threadId": ACTIVE,
                "collaborationMode": native(mode),
            }:
                await self.announce(mode)
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        self.verify_reads({"thread/settings/update"})
        assert self.loaded == {ACTIVE}
        count = (6 if "--narrow" in sys.argv else 12) if mode == "python" or self.require_goals else 0
        assert self.calls("thread/settings/update") == [
            {"threadId": ACTIVE, "collaborationMode": native("default" if n % 2 else "plan")}
            for n in range(count)
        ]
        assert self.calls("collaborationMode/list") == ([{}] if count else [])
        assert len(self.calls("thread/goal/get")) == count
        assert self.mode == "default"


if __name__ == "__main__":
    run_single(ModeTarget, "plan_modes_pair.mjs", __doc__)
