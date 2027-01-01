"""Drive read-only synthetic SSH notifications while the browser inspects a delayed history page."""

import asyncio
from contextlib import asynccontextmanager, suppress
import os
from unittest.mock import patch

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single

ORDER = (
    "part",
    "tail",
    "anchor",
    "show",
    "finish",
    "batch0",
    "batch1",
    "batch2",
    "batch3",
    "batch4",
    "seen",
    "next",
)
NEXT = "new-observation"
OLDER = "old-observation"


class LiveReader(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = True
        self.text = "\n\n".join(["Reading start"] + [f"Section {i}" for i in range(38)])
        self.stages = []

    @asynccontextmanager
    async def listen(self):
        async with super().listen() as host:
            # The private child process can advance only this fixed sequence.
            # No page, service or remote host receives the coordination file.
            marker = self.root / "reader-stage"
            marker.touch(mode=0o600)
            with patch.dict(os.environ, {"FE5_READER_STAGE": str(marker)}):
                task = asyncio.create_task(self.events(marker))
                try:
                    yield host
                finally:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

    async def events(self, marker):
        for index, name in enumerate(ORDER):
            while marker.stat().st_size <= index:
                await asyncio.sleep(0.02)
            assert marker.read_bytes()[index] == index + 1
            self.stages.append(name)
            if name in ("part", "tail", "anchor", "seen"):
                await self.append("\n\nAdditional " + name)
            elif name in ("show", "finish"):
                done = name == "finish"
                item = {
                    "id": "sample",
                    "type": "commandExecution",
                    "status": "completed" if done else "inProgress",
                    "command": "Stored observation",
                    "aggregatedOutput": "Complete record" if done else "Partial record",
                }
                await self.emit("item/completed" if done else "item/started", turnId=TURN, item=item)
            elif name.startswith("batch"):
                start = 6 * int(name[-1])
                for n in range(start, start + 6):
                    item = {
                        "type": "commandExecution",
                        "id": f"row-{n}",
                        "command": f"Observation {n}",
                        "status": "completed",
                        "aggregatedOutput": "",
                    }
                    await self.emit("item/completed", turnId=TURN, item=item)
            elif name == "next":
                await self.emit("turn/completed", turn={"id": TURN, "status": "completed", "items": []})
                await self.emit("turn/started", turn={"id": NEXT, "status": "inProgress", "items": []})
                await self.emit(
                    "item/started",
                    turnId=NEXT,
                    item={"id": "fresh", "type": "agentMessage", "text": "Another turn"},
                )

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == SAVED:
            return {"data": []}
        if params.get("threadId") == ACTIVE:
            if method == "thread/turns/list":
                order = ([NEXT] if "next" in self.stages else []) + [TURN, OLDER]
                turn = params.get("cursor") or order[0]
                i = order.index(turn)
                row = {
                    "id": turn,
                    "status": "inProgress" if i == 0 else "completed",
                    "itemsView": "notLoaded",
                    "items": [],
                }
                return {"data": [row], "nextCursor": order[i + 1] if i + 1 < len(order) else None}
            if method == "thread/items/list":
                turn = params["turnId"]
                key, text = {
                    TURN: ("answer", self.text),
                    OLDER: ("prior", "Previous independent message"),
                    NEXT: ("fresh", "Another turn"),
                }[turn]
                return {"data": [{"turnId": turn, "item": {"id": key, "type": "agentMessage", "text": text}}]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert tuple(self.stages) == ORDER
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p["currentAccountOnly"] for p in self.calls("thread/list"))
        assert not self.responses
        assert not {f.get("method") for f in self.frames} - {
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
        activities = [
            p["turnId"]
            for p in self.calls("thread/items/list")
            if p["threadId"] == ACTIVE and not p.get("deferOutput")
        ]
        assert activities == ([TURN, NEXT] if mode == "python" else [])


if __name__ == "__main__":
    run_single(LiveReader, "live_reading_pair.mjs", __doc__)
