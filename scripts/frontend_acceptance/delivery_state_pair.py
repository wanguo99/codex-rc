"""Model a failed turn or replace the active turn during interrupt preflight.

Run --case failed|swap. Neither scenario permits native interruption.
"""

from delivery_pair import FIRST
from delivery_turn_pair import NativeShifts
from rust_fixture import ACTIVE, TURN
from task_fixture_pair import run_cases


class DeliveryState(NativeShifts):
    def __init__(self, home, variant):
        super().__init__(home)
        self.swap = variant == "swap"
        if self.swap:
            self.running = True
            self.current = TURN

    def meta(self, thread):
        data = super().meta(thread)
        if thread == ACTIVE and not self.swap and not self.running:
            data["status"] = {"type": "systemError"}
        return data

    async def reply(self, ws, method, params):
        if method == "thread/turns/list" and params["threadId"] == ACTIVE:
            rows = []
            if self.running:
                rows.append(
                    {
                        "id": self.current or TURN,
                        "status": "inProgress",
                        "items": [],
                        "itemsView": "notLoaded",
                    }
                )
            if not self.swap:
                rows.append(
                    {
                        "id": "prior",
                        "status": "failed",
                        "error": {"message": "Synthetic failed turn"},
                        "items": [],
                        "itemsView": "notLoaded",
                    }
                )
            return {"data": rows[: params.get("limit", len(rows))]}
        if method == "thread/items/list" and params["threadId"] == ACTIVE:
            if self.swap:
                return {
                    "data": [
                        {
                            "turnId": self.current,
                            "item": {"id": "anchor", "type": "agentMessage", "text": "Synthetic active"},
                        }
                    ]
                }
            rows = [{"turnId": TURN, "item": item} for item in reversed(self.items)]
            rows.append(
                {
                    "turnId": "prior",
                    "item": {
                        "id": "old",
                        "type": "userMessage",
                        "content": [{"type": "text", "text": "Do not repeat this old input"}],
                    },
                }
            )
            return {"data": rows[: params.get("limit", len(rows))]}
        return await super().reply(ws, method, params)

    async def stage(self, action):
        assert self.swap and not self.steps and action == "swap" and self.current == TURN
        self.steps.append(action)
        await self.finish()
        await self.begin("replaced")

    def verify(self, mode):
        send = not self.swap and mode == "python"
        assert not self.errors and self.steps == (["swap"] if self.swap else [])
        assert not self.swap or self.current == "replaced"
        self.verify_delivery([("turn/start", FIRST)] if send else [], running=send or self.swap)


if __name__ == "__main__":
    run_cases(DeliveryState, "delivery_state_pair.mjs", __doc__, ("failed", "swap"))
