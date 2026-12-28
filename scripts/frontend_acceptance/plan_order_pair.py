"""Check plan ordering and mobile gestures against one isolated, synthetic reader.

Only the fixture emits progress events. The browser cannot start or change a turn.
"""

import asyncio
import json

from rust_fixture import ACTIVE, TURN
from single_target import run_single
from transcript_pair import ReaderTarget

LIVE = "fixture-live"
HISTORY = "76b80000-5000-4000-8000-000000000003"


def steps(label):
    return [
        dict(step=f"{label} {i}", status=status)
        for i, status in enumerate(["completed", "pending", "inProgress", "completed", "pending"], 1)
    ]


async def push(ws, method, **data):
    await ws.send(json.dumps({"method": method, "params": {"threadId": ACTIVE, **data}}))


class PlanTarget(ReaderTarget):
    preview = False

    def __init__(self, home):
        super().__init__(home)
        self.started = False
        self.shifted = False
        self.change = None

    async def next_plan(self):
        # Let the initial history response settle before emitting a later live turn.
        await asyncio.sleep(0.2)
        await self.emit("turn/started", turn={"id": LIVE, "status": "inProgress", "items": []})
        await self.emit("turn/plan/updated", turnId=LIVE, plan=steps("current"))
        self.shifted = True

    def meta(self, thread):
        row = super().meta(thread)
        if thread == HISTORY:
            row["name"] = "archived fixture"
        return row

    async def rpc(self, ws, method, params):
        thread = params.get("threadId")
        if method == "thread/list" and params["archived"]:
            return {
                "data": [self.meta(HISTORY)] if HISTORY in params.get("includedThreadIds", [HISTORY]) else []
            }
        if thread == HISTORY and method in ("thread/turns/list", "thread/items/list"):
            return {"data": []}
        if method == "thread/resume" and thread == ACTIVE and not self.started:
            self.started = True
            await push(ws, "turn/plan/updated", turnId=TURN, plan=steps("earlier"))
        if method == "thread/items/list" and thread == ACTIVE and self.started and self.change is None:
            self.change = asyncio.create_task(self.next_plan())
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.started and self.change.done()
        self.change.result()
        assert self.shifted
        assert self.auth and set(self.paths) == {self.expected_path} and self.loaded == {ACTIVE}
        assert not self.responses
        for frame in self.frames:
            method = frame.get("method", "")
            assert not method.startswith(("turn/", "command/", "terminal/"))
            assert method not in {
                "thread/start",
                "thread/archive",
                "thread/unarchive",
                "thread/delete",
                "thread/settings/update",
                "thread/name/set",
            }
            if method == "thread/resume":
                assert frame["params"]["threadId"] == ACTIVE


if __name__ == "__main__":
    run_single(PlanTarget, "plan_order_pair.mjs", __doc__)
