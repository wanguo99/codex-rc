"""Confirm a progress request after clarification. FE8_START_ACTIVE=1 uses an existing turn."""

import os
from uuid import UUID

from plan_generation_pair import PROMPTS
from plan_wait_pair import WaitTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single

RUNNING = os.environ.get("FE8_START_ACTIVE") == "1"
METHOD = "turn/steer" if RUNNING else "turn/start"
PROMPT = PROMPTS[3 if RUNNING else 2]


class ClarificationTarget(WaitTarget):
    sequence = ("default",)
    progress = PROMPT

    def __init__(self, home):
        super().__init__(home)
        self.running = RUNNING

    async def rpc(self, ws, method, params):
        if method == METHOD:
            if (
                self.mode != "default"
                or self.running != RUNNING
                or params.get("input") != [{"type": "text", "text": self.progress}]
            ):
                return {}
            if RUNNING:
                item = {
                    "id": "synthetic-early",
                    "type": "userMessage",
                    "content": params["input"],
                    "clientId": params["clientUserMessageId"],
                }
                self.items.append({"turnId": TURN, "item": item})
                await self.emit("item/completed", turnId=TURN, item=item)
                result = {"turnId": TURN}
            else:
                result = await super().rpc(ws, method, params)
            self.sequence = ("default", "clarification")
            return result
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        self.verify_reads({METHOD})
        assert self.loaded == {ACTIVE} and self.mode == "default"
        assert self.running is (RUNNING and mode == "rust" and not require_current)
        calls = self.calls(METHOD)
        assert len(calls) == (1 if mode == "python" or require_current else 0)
        for q in calls:
            key = q["clientUserMessageId"]
            assert str(UUID(key)) == key
            assert q == {
                "threadId": ACTIVE,
                **({"expectedTurnId": TURN} if RUNNING else {}),
                "input": [{"type": "text", "text": self.progress}],
                "clientUserMessageId": key,
            }


if __name__ == "__main__":
    run_single(ClarificationTarget, "plan_clarification_pair.mjs", __doc__)
