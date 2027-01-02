"""In-memory goal refusal, concurrent mode recheck and stale message rejection."""

from plan_modes_pair import ModeTarget, native
from rust_fixture import ACTIVE
from single_target import run_single


class RefusalTarget(ModeTarget):
    sequence = ("default",)

    def __init__(self, home):
        super().__init__(home)
        self.goal = {
            "threadId": ACTIVE,
            "objective": "synthetic active objective",
            "status": "active",
            "updatedAt": 123,
            "timeUsedSeconds": 8,
            "tokensUsed": 12,
        }
        self.reads = []

    async def advance(self, step):
        if step == "clear":
            self.goal = None
            await self.emit("thread/goal/cleared")
        else:
            await self.announce("plan" if step == "conflict" else "default")

    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            self.sequence = ("default", "clear", "peer", "conflict", "reset")
            self.reads.append(bool(self.goal))
            return {"goal": self.goal}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        self.verify_reads({"thread/settings/update"})
        assert self.loaded == {ACTIVE} and not self.running and self.mode == "default"
        assert self.reads == ([True, False] if mode == "python" else [])
        assert self.calls("thread/settings/update") == (
            [{"threadId": ACTIVE, "collaborationMode": native("plan")}] if mode == "python" else []
        )


if __name__ == "__main__":
    run_single(RefusalTarget, "plan_refusal_pair.mjs", __doc__)
