"""Plan generation, revision and progress messages on a synthetic native stream only."""

from uuid import UUID

from plan_modes_pair import ModeTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single


def discussion(verb):
    return f"请根据已讨论的需求和反馈{verb}方案，按阶段列出实施步骤和验收条件。只讨论，不执行任务或修改文件。"


def progress(body):
    return (
        "请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。"
        "已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。"
        + body
        + "工具不可用时请说明并在对话中列出进度。"
    )


PROMPTS = (
    discussion("生成"),
    discussion("修订"),
    progress("只核对进度，不启动开发。"),
    progress("从当前进度继续，每完成一个阶段就更新完整清单。"),
)
ACTIVE_SEQUENCE = ("plan", "proposal", "revision", "default", "steps")


class GenerationTarget(ModeTarget):
    prompts = PROMPTS
    active_sequence = ACTIVE_SEQUENCE
    sequence = ("plan", "default")

    def __init__(self, home):
        super().__init__(home)
        self.turn = TURN
        self.sent = []
        self.history = []

    async def advance(self, step):
        if step in ("plan", "default"):
            await self.announce(step)
            return
        if step == "steps":
            await self.emit(
                "turn/plan/updated",
                turnId=self.turn,
                plan=[{"step": "check synthetic phases", "status": "inProgress"}],
            )
            return
        item = {"type": "plan", "id": step, "text": "synthetic " + step}
        self.history.append({"turnId": self.turn, "item": item})
        await self.emit("item/completed", turnId=self.turn, item=item)
        self.running = False
        await self.emit("turn/completed", turn={"id": self.turn, "status": "completed", "items": [item]})
        await self.emit("thread/status/changed", status={"type": "idle"})

    async def rpc(self, ws, method, params):
        if method in {"turn/start", "turn/steer"}:
            index = len(self.sent)
            self.sequence = self.active_sequence
            if index >= len(self.prompts) or params.get("input") != [
                {"type": "text", "text": self.prompts[index]}
            ]:
                return {}
            self.sent.append(self.mode)
            if method == "turn/start":
                self.running = True
                self.turn = f"synthetic-{index}"
                turn = {"id": self.turn, "status": "inProgress", "items": []}
                await self.emit("turn/started", turn=turn)
            item = {
                "type": "userMessage",
                "id": f"input-{index}",
                "content": params["input"],
                "clientId": params["clientUserMessageId"],
            }
            self.history.append({"turnId": self.turn, "item": item})
            await self.emit("item/completed", turnId=self.turn, item=item)
            return {"turn": turn} if method == "turn/start" else {"turnId": self.turn}
        result = await super().rpc(ws, method, params)
        if params.get("threadId") == ACTIVE and method == "thread/turns/list":
            result["data"][0]["id"] = self.turn
        if params.get("threadId") == ACTIVE and method == "thread/items/list":
            result["data"] = (list(reversed(self.history)) + result["data"])[: params.get("limit", 100)]
        return result

    def verify(self, mode):
        self.verify_sent(["plan", "plan", "default", "default"] if mode == "python" else [])

    def verify_sent(self, expected_modes):
        self.verify_reads({"turn/start", "turn/steer"})
        assert self.loaded == {ACTIVE} and not self.calls("thread/goal/get")
        assert self.sent == expected_modes
        writes = [
            (f["method"], f["params"]) for f in self.frames if f.get("method") in {"turn/start", "turn/steer"}
        ]
        assert len(writes) == len(self.sent)
        ids = set()
        for index, (method, params) in enumerate(writes):
            operation = params["clientUserMessageId"]
            assert operation not in ids and str(UUID(operation)) == operation
            ids.add(operation)
            assert method == ("turn/steer" if index >= 3 else "turn/start")
            expected = {
                "threadId": ACTIVE,
                "input": [{"type": "text", "text": self.prompts[index]}],
                "clientUserMessageId": operation,
            }
            if index >= 3:
                expected["expectedTurnId"] = "synthetic-2"
            assert params == expected


if __name__ == "__main__":
    run_single(GenerationTarget, "plan_generation_pair.mjs", __doc__)
