"""Exercise a partial turn and reading checkpoints over a disposable, enrolled history target."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

TURN = "split-turn"
TOTAL = 35


class CheckpointTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False
        self.lookups = 0

    async def rpc(self, ws, method, params):
        if params.get("threadId") == SAVED:
            if method == "thread/turns/list":
                if "cursor" not in params:
                    return {"data": []}
                self.lookups += 1
                # Every continuation sees an older metadata snapshot for the
                # same turn. It cannot erase the already observed completion.
                row = {
                    "id": TURN,
                    "itemsView": "notLoaded",
                    "items": [],
                    "startedAt": 100,
                    "status": "inProgress",
                }
                if self.lookups == 1:
                    row.update(status="completed", completedAt=107, durationMs=7000)
                return {"data": [row]}
            if method == "thread/items/list":
                if not params.get("turnId"):
                    return {"data": []}
                start = int(params["cursor"] or 0)
                end = min(start + params["limit"], TOTAL)
                records = []
                for i in range(start, end):
                    n = TOTAL - i
                    message = {"id": f"line-{n}", "type": "agentMessage", "text": f"Section {n}"}
                    records.append({"turnId": TURN, "item": message})
                return {"data": records, "nextCursor": str(end) if end < TOTAL else None}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p["currentAccountOnly"] for p in self.calls("thread/list"))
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
            "thread/unsubscribe",
        }
        items = [p for p in self.calls("thread/items/list") if p["threadId"] == SAVED and p.get("turnId")]
        assert all(
            p["sortDirection"] == "desc"
            and p.get("deferImages")
            and p["turnId"] == TURN
            and 0 < p["limit"] <= 16
            for p in items
        )
        assert any(int(p.get("cursor") or 0) + p["limit"] >= TOTAL for p in items)
        assert self.lookups >= (3 if mode == "rust" else 2)


if __name__ == "__main__":
    run_single(CheckpointTarget, "reading_checkpoints_pair.mjs", __doc__)
