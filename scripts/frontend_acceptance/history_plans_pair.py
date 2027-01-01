"""Check inert plan text in ordinary history. No resume or write to the unloaded thread."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

KEYS = ("primary", "long", "duplicate")
STEPS = {
    "primary": [
        {
            "id": "shared",
            "type": "plan",
            "text": "## Single proposal\n\n**Visible once**",
            "status": "completed",
        }
    ],
    "long": [
        {
            "id": "shared",
            "type": "plan",
            "text": "Long proposal " + "point " * 10000 + "end of long item",
            "status": "completed",
        }
    ],
    "duplicate": [
        {"id": "duplicate-id", "type": "agentMessage", "text": "Stored response"},
        {"id": "duplicate-id", "type": "plan", "text": "Other incompatible form"},
    ],
}


class PlanTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False

    async def rpc(self, ws, method, params):
        if params.get("threadId") == SAVED:
            if method == "thread/turns/list":
                if "cursor" not in params:
                    return {"data": []}
                index = int(params["cursor"] or 0)
                row = {"id": KEYS[index], "itemsView": "notLoaded", "items": [], "status": "completed"}
                return {"data": [row], "nextCursor": str(index + 1) if index + 1 < len(KEYS) else None}
            if method == "thread/items/list" and not params.get("turnId"):
                return {"data": []}
            if method in {"thread/items/list", "thread/items/read"}:
                turn = params["turnId"]
                return {
                    "data": [
                        {"turnId": turn, "item": item, "startedAtMs": 1000, "completedAtMs": 2300}
                        for item in STEPS[turn]
                    ]
                }
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert [
            q["turnId"] for q in self.calls("thread/items/list") if q["threadId"] == SAVED and q.get("turnId")
        ] == list(KEYS)
        assert self.calls("thread/items/read") == (
            [{"threadId": SAVED, "turnId": "long", "itemIds": ["shared"]}] * 3 if mode == "python" else []
        )
        assert not {j.get("method") for j in self.frames} - {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
            "thread/items/read",
            "thread/unsubscribe",
        }


if __name__ == "__main__":
    run_single(PlanTarget, "history_plans_pair.mjs", __doc__)
