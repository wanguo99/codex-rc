"""Real native plan updates and read-only goal previews, all data synthetic."""

from plan_fixture import PlanTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single

FIRST = "# Earlier proposal\n\nSimple phase"
REVISED = "# Revised proposal\n\n" + "\n\n".join(f"Acceptance condition {i}" for i in range(1, 45))


class ProposalTarget(PlanTarget):
    sequence = ("first", "fragment", "revised", "shortened")

    def __init__(self, home):
        super().__init__(home)
        self.turn = TURN

    async def advance(self, step):
        if step in {"fragment", "shortened"}:
            self.running = True
            self.turn = "fixture-turn-" + step
            await self.emit("turn/started", turn={"id": self.turn, "status": "inProgress", "items": []})
        if step == "fragment":
            await self.emit(
                "item/plan/delta", turnId=self.turn, itemId="candidate-revised", delta="pending only"
            )
        else:
            item = {"type": "plan", "id": "candidate-" + step, "text": FIRST if step == "first" else REVISED}
            if step == "shortened":
                item.update(text="shortened preview", truncatedText=True)
            await self.emit("item/completed", turnId=self.turn, item=item)
        marker = " cue-" + step
        self.text += marker
        await self.emit("item/agentMessage/delta", turnId=self.turn, itemId="answer", delta=marker)
        if step != "fragment":
            self.running = False
            await self.emit("turn/completed", turn={"id": self.turn, "status": "completed", "items": [item]})
            await self.emit("thread/status/changed", status={"type": "idle"})

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if params.get("threadId") == ACTIVE and method == "thread/turns/list":
            result["data"][0]["id"] = self.turn
        if params.get("threadId") == ACTIVE and method == "thread/items/list":
            result["data"][0]["turnId"] = self.turn
        return result

    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE} and bool(self.calls("thread/goal/get")) == (mode == "python")


if __name__ == "__main__":
    run_single(ProposalTarget, "plan_proposals_pair.mjs", __doc__)
