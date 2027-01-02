"""Switch to a synthetic peer turn while the browser verifies an ordinary message."""

from uuid import UUID
from plan_preflight_pair import PEER, PreflightTarget
from rust_fixture import ACTIVE
from single_target import run_single

TEXT = "paired ordinary note"


class FollowTarget(PreflightTarget):
    sequence = ("default", "peer")

    def __init__(self, home):
        super().__init__(home)
        self.sent = None

    async def rpc(self, ws, method, params):
        if method == "turn/steer":
            if not self.running or params.get("expectedTurnId") != PEER or self.sent:
                return {}
            self.sent = {
                "type": "userMessage",
                "id": "submitted-follow",
                "content": params["input"],
                "clientId": params["clientUserMessageId"],
            }
            await self.emit("item/completed", turnId=PEER, item=self.sent)
            return {"turnId": PEER}
        result = await super().rpc(ws, method, params)
        if self.sent and method == "thread/items/list" and params["threadId"] == ACTIVE:
            result["data"] = [{"turnId": PEER, "item": self.sent}, *result["data"]][
                : params.get("limit", 100)
            ]
        return result

    def verify(self, mode):
        self.verify_reads({"turn/steer"})
        assert self.loaded == {ACTIVE} and self.running and self.mode == "default" and self.sent
        key = self.sent["clientId"]
        assert str(UUID(key)) == key
        assert self.calls("turn/steer") == [
            {
                "threadId": ACTIVE,
                "expectedTurnId": PEER,
                "input": [{"type": "text", "text": TEXT}],
                "clientUserMessageId": key,
            }
        ]


if __name__ == "__main__":
    run_single(FollowTarget, "plan_follow_pair.mjs", __doc__)
