"""Exercise three goal-start outcomes on one synthetic, loopback-only thread."""

from time import monotonic
from uuid import UUID

from codex_rc.server.goal_start import START_MESSAGE
from rust_fixture import ACTIVE, TURN
from single_target import run_single
from task_fixture_pair import GoalTarget, THREAD, update

OBJECTIVES = ("合成排队目标", "合成启动目标", "合成已开工目标")


class Launch(GoalTarget):
    index = 0
    reads = 0
    tail = TURN
    queued = None
    sent = None

    async def rpc(self, ws, method, params):
        if method == "thread/goal/set":
            self.index += 1
            self.reads = 0
            self.start = monotonic()
            if self.index == 3:
                self.tail = "synthetic-finished"
                turn = {"id": self.tail, "items": []}
                await self.emit("turn/started", turn={**turn, "status": "inProgress"})
                await self.emit("turn/completed", turn={**turn, "status": "completed"})
                await self.emit("thread/status/changed", status={"type": "idle"})
        if method == "thread/goal/get" and self.goal:
            self.reads += 1
            if self.index == 1 and self.reads == 2:
                self.clock += 1
                self.goal = {**self.goal, "status": "paused", "updatedAt": self.clock}
        if method == "thread/queue/list" and self.index == 1:
            self.queued = monotonic() - self.start
            return {"data": [{"id": "pending"}]}
        if method == "turn/start":
            self.sent = monotonic() - self.start
            self.tail = "synthetic-complete"
            return {"turn": {"id": self.tail, "status": "completed", "items": []}}
        result = await super().rpc(ws, method, params)
        if method == "thread/turns/list" and params.get("threadId") == ACTIVE:
            result["data"][0]["id"] = self.tail
        if method == "thread/items/list" and params.get("threadId") == ACTIVE:
            result["data"][0]["turnId"] = self.tail
        return result

    def verify(self, backend):
        if backend == "rust" and not self.require_goals:
            self.verify_scope(backend)
            return
        (message,) = self.calls("turn/start")
        ident = message["clientUserMessageId"]
        assert str(UUID(ident)) == ident
        self.verify_scope(
            backend,
            [
                update(status="active", objective=OBJECTIVES[0]),
                update(),
                update(status="active", objective=OBJECTIVES[1]),
                (
                    "turn/start",
                    {
                        **THREAD,
                        "input": [{"type": "text", "text": START_MESSAGE}],
                        "clientUserMessageId": ident,
                    },
                ),
                update(),
                update(status="active", objective=OBJECTIVES[2]),
            ],
        )
        assert self.queued >= 2 and self.sent >= 2 and self.index == 3
        assert len(self.calls("thread/queue/list")) == 2
        actions = [item["method"] for item in self.frames]
        queued = actions.index("thread/queue/list", actions.index("thread/queue/list") + 1)
        between = actions[queued + 1 : actions.index("turn/start")]
        assert "thread/read" in between and "thread/goal/get" in between and "account/read" in between


if __name__ == "__main__":
    run_single(Launch, "goal_launch_pair.mjs", __doc__)
