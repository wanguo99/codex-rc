"""Read-only checks for goal launch restrictions on an isolated, synthetic target."""

from goal_plan_pair import PROPOSAL
from plan_modes_pair import ModeTarget, native
from rust_fixture import ACTIVE, TURN, question
from task_fixture_pair import THREAD, run_cases

CASES = {
    "manual": ("request", "settled", "partial", "default"),
    "proposal": (
        "request",
        "settled",
        "busy",
        "idle",
        "unknown",
        "default",
        "partial",
        "default",
        "revised",
    ),
    "permission": ("default", "default"),
}


class Limits(ModeTarget):
    def __init__(self, root, case):
        super().__init__(root)
        self.sequence = CASES[case]
        self.turns = {TURN: [] if case == "manual" else [PROPOSAL]}

    async def advance(self, step):
        if step == "request":
            self.pending = question()
            await self.broadcast(self.pending)
        elif step == "settled":
            await self.resolve()
        elif step == "busy":
            self.running = True
            self.turn = "synthetic-other"
            self.turns[self.turn] = []
            await self.emit("turn/started", turn={"id": self.turn, "status": "inProgress", "items": []})
        elif step == "idle":
            self.running = False
            await self.emit("turn/completed", turn={"id": self.turn, "status": "completed", "items": []})
            await self.emit("thread/status/changed", status={"type": "idle"})
        elif step in {"unknown", "partial"}:
            # A native settings notice may establish neither mode nor revision,
            # or establish a known mode without enough data to issue a revision.
            settings = {"model": "fixture", "effort": "high"}
            if step == "partial":
                settings["collaborationMode"] = {"mode": "default"}
            await self.emit("thread/settings/updated", threadSettings=settings)
        elif step == "revised":
            self.turn = "synthetic-plan"
            self.turns[self.turn] = []
            self.running = True
            await self.emit("turn/started", turn={"id": self.turn, "status": "inProgress", "items": []})
            proposal = {**PROPOSAL, "id": "next-proposal", "text": "合成替换方案"}
            self.turns[self.turn].append(proposal)
            await self.emit("item/completed", turnId=self.turn, item=proposal)
            self.running = False
            await self.emit(
                "turn/completed", turn={"id": self.turn, "status": "completed", "items": [proposal]}
            )
            await self.emit("thread/status/changed", status={"type": "idle"})
        else:
            await self.announce(step)

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "initialize":
            result.update(userAgent="synthetic/0.180.0", codexHome="/synthetic/.codex")
        if method == "thread/resume":
            result.update(model="fixture", reasoningEffort="high", collaborationMode=native(self.mode))
            if self.turns[TURN]:
                result["initialTurnsPage"] = {
                    "data": [{"id": TURN, "status": "completed", "items": self.turns[TURN]}]
                }
        # Transcript reads are scoped to one native turn. Keep the replacement
        # plan out of requests for the original proposal, including late reads.
        if method == "thread/turns/list" and params.get("threadId") == ACTIVE:
            ids = list(self.turns)
            turn = params.get("cursor") or ids[-1]
            row = result["data"][0]
            row["id"] = turn
            if turn != ids[-1]:
                row["status"] = "completed"
            if turn != TURN:
                result["nextCursor"] = ids[ids.index(turn) - 1]
        if method == "thread/items/list" and params.get("threadId") == ACTIVE:
            turn = params["turnId"]
            rows = result["data"] if turn == TURN else []
            rows.extend({"turnId": turn, "item": item} for item in self.turns[turn])
            result["data"] = rows[: params["limit"]]
        return result

    def verify(self, backend):
        if backend == "rust":
            self.sequence = ()
        self.verify_reads()
        assert self.loaded == {ACTIVE} and self.pending is None and not self.running
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.calls("thread/goal/get") == ([THREAD] if backend == "python" else [])


if __name__ == "__main__":
    run_cases(Limits, "goal_limits_pair.mjs", __doc__, tuple(CASES))
