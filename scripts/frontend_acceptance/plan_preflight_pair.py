"""Synthetic mode, turn and question changes as client rechecks plan intent. No dispatch."""

from plan_modes_pair import ModeTarget
from rust_fixture import ACTIVE, question
from single_target import run_single

PEER = "synthetic-peer-turn"


class PreflightTarget(ModeTarget):
    sequence = ("default", "typed", "reset", "discussion", "ordinary", "peer", "question")

    async def advance(self, step):
        if step == "peer":
            self.running = True
            await self.emit("turn/started", turn={"id": PEER, "status": "inProgress", "items": []})
            await self.emit(
                "item/completed",
                turnId=PEER,
                item={
                    "id": "peer-input",
                    "type": "userMessage",
                    "content": [{"type": "text", "text": "synthetic peer input"}],
                },
            )
        elif step == "question":
            self.pending = question()
            self.pending["params"]["turnId"] = PEER
            await self.broadcast(self.pending)
        else:
            await self.announce("plan" if step in {"discussion", "typed"} else "default")

    async def rpc(self, ws, method, params):
        data = await super().rpc(ws, method, params)
        if self.running and method == "thread/turns/list" and params["threadId"] == ACTIVE:
            data["data"][0]["id"] = PEER
        return data

    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE} and self.pending and self.running
        assert self.mode == "default" and not self.calls("thread/goal/get")


if __name__ == "__main__":
    run_single(PreflightTarget, "plan_preflight_pair.mjs", __doc__)
