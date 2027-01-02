"""Check one synthetic message, the native echo, and its independent acknowledgment.

Repeat with --case before|after|lost|text|many|other|unknown. No real command is run.
"""

from delivery_pair import FIRST
from delivery_turn_pair import NativeShifts
from rust_fixture import ACTIVE, TURN
from task_fixture_pair import run_cases

CASES = ("before", "after", "lost", "text", "many", "other", "unknown")
OTHER = "00000000-0000-4000-8000-000000000012"


class Echo(NativeShifts):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        self.running = True
        self.operation = None
        self.items = [{"id": "anchor", "type": "agentMessage", "text": "Synthetic echo anchor."}]

    async def reply(self, ws, method, params):
        if method == "turn/steer":
            assert not self.operation and params["clientUserMessageId"] != OTHER
            assert params["input"] == [{"type": "text", "text": FIRST}]
            self.operation = params["clientUserMessageId"]
            return {"turnId": TURN}
        if method == "thread/items/list" and params["threadId"] == ACTIVE:
            return {
                "data": [{"turnId": TURN, "item": row} for row in reversed(self.items)][: params["limit"]]
            }
        if method == "thread/turns/list" and params["threadId"] == ACTIVE:
            return {"data": [{"id": TURN, "status": "inProgress", "items": [], "itemsView": "notLoaded"}]}
        return await super().reply(ws, method, params)

    async def stage(self, action):
        assert self.operation and not self.responses and self.clients
        assert action == ("correct" if self.steps else "echo")
        self.steps.append(action)
        for index in range(2 if self.case == "many" else 1):
            item = {
                "id": "synthetic-" + action + str(index),
                "type": "userMessage",
                "content": [{"type": "text", "text": FIRST}],
            }
            if self.case in {"before", "after", "lost"} or action == "correct":
                item["clientId"] = self.operation
            if self.case == "other":
                item["clientId"] = OTHER
            self.items.append(item)
            await self.emit(
                "item/completed", turnId=TURN, item=item, startedAtMs=1700000000000 + len(self.items)
            )

    def verify(self, mode):
        assert self.operation and not self.errors
        assert self.steps == (["echo", "correct"] if self.case == "text" else ["echo"])
        self.verify_delivery([("turn/steer", FIRST)], running=True)


if __name__ == "__main__":
    run_cases(Echo, "delivery_echo_pair.mjs", __doc__, CASES)
