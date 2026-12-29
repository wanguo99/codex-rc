"""Keep an earlier real directory while confirming a newer mode and two clarification turns."""

from uuid import UUID
from plan_modes_pair import ModeTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single


PROGRESS = (
    "请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。"
    "已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。"
    "只核对进度，不启动开发。工具不可用时请说明并在对话中列出进度。"
)


class WaitTarget(ModeTarget):
    progress = PROGRESS
    sequence = ("plan", "default")

    def __init__(self, home):
        super().__init__(home)
        self.turn = TURN
        self.items = []

    async def advance(self, step):
        if step in {"plan", "default"}:
            await self.announce(step)
            return
        item = {"id": "reply-" + step, "type": "agentMessage", "text": "please clarify " + step}
        self.items.append({"turnId": self.turn, "item": item})
        await self.emit("item/completed", turnId=self.turn, item=item)
        self.running = False
        await self.emit("turn/completed", turn={"id": self.turn, "status": "completed", "items": [item]})
        await self.emit("thread/status/changed", status={"type": "idle"})

    async def rpc(self, ws, method, params):
        if method == "turn/start":
            if (
                self.mode != "default"
                or self.running
                or params["input"] != [{"type": "text", "text": self.progress}]
            ):
                return {}
            self.sequence = ("plan", "default", "first", "second")
            self.turn = f"clarification-{len(self.calls(method))}"
            self.running = True
            turn = {"id": self.turn, "status": "inProgress", "items": []}
            await self.emit("turn/started", turn=turn)
            item = {
                "type": "userMessage",
                "id": "input-" + self.turn,
                "content": params["input"],
                "clientId": params["clientUserMessageId"],
            }
            self.items.append({"turnId": self.turn, "item": item})
            await self.emit("item/completed", turnId=self.turn, item=item)
            return {"turn": turn}
        result = await super().rpc(ws, method, params)
        if method == "thread/turns/list" and params["threadId"] == ACTIVE:
            result["data"][0]["id"] = self.turn
        if method == "thread/items/list" and params["threadId"] == ACTIVE:
            result["data"] = (list(reversed(self.items)) + result["data"])[: params.get("limit", 100)]
        return result

    def verify(self, mode):
        self.verify_reads({"turn/start"})
        assert self.loaded == {ACTIVE} and not self.running and self.mode == "default"
        starts = self.calls("turn/start")
        assert len(starts) == (2 if mode == "python" else 0)
        ids = set()
        for q in starts:
            key = q["clientUserMessageId"]
            assert key not in ids and str(UUID(key)) == key
            ids.add(key)
            assert q == {
                "threadId": ACTIVE,
                "clientUserMessageId": key,
                "input": [{"type": "text", "text": self.progress}],
            }


if __name__ == "__main__":
    run_single(WaitTarget, "plan_wait_pair.mjs", __doc__)
