"""Inspect cold clocks without history resume. Item and turn boundaries are intentionally distinct."""

from uuid import uuid4
import json
from datetime import datetime

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single
from task_fixture_pair import READS


class ClockTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.clocks = [SAVED, *[str(uuid4()) for _ in range(8)]]
        self.saved.update(self.clocks)
        self.running = False
        self.noon = int(datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp())
        self.failed = 0

    async def handle(self, ws):
        # Temporary failure on the history-items source. A turn-only reader
        # never asks for this method and cannot be credited with this retry.
        class Timed:
            send = staticmethod(ws.send)

            async def __aiter__(stream):
                async for raw in ws:
                    frame = json.loads(raw)
                    if (
                        frame.get("method") == "thread/items/list"
                        and frame.get("params", {}).get("threadId") == self.clocks[3]
                        and self.failed < 2
                    ):
                        self.failed += 1
                        self.frames.append(frame)
                        await ws.send(
                            json.dumps(
                                {
                                    "id": frame["id"],
                                    "error": {"code": -32000, "message": "synthetic unavailable"},
                                }
                            )
                        )
                    else:
                        yield raw

        await super().handle(Timed())

    def meta(self, thread):
        data = super().meta(thread)
        if thread in self.clocks:
            n = self.clocks.index(thread) + 1
            data.update(name=f"clock {n}", updatedAt=100 + n)
        return data

    async def rpc(self, ws, method, params):
        if method == "thread/list" and "includedThreadIds" not in params:
            return {"data": [self.meta(k) for k in [ACTIVE, *self.clocks]]}
        thread = params.get("threadId")
        if thread in self.clocks:
            n = self.clocks.index(thread) + 1
            start = self.noon if n == 9 else 1700000000 + n * 3600
            if method == "thread/turns/list":
                return {
                    "data": [
                        {
                            "id": TURN,
                            "startedAt": start,
                            "completedAt": start + 90,
                            "status": "completed",
                            "itemsView": "notLoaded",
                            "items": [],
                        }
                    ]
                }
            if method == "thread/items/list":
                question = {
                    "type": "userMessage",
                    "id": "input",
                    "content": [{"type": "text", "text": "synthetic"}],
                }
                answer = {"type": "agentMessage", "id": "answer", "text": "synthetic"}
                if n != 2:
                    question["startedAtMs"] = (start + 10) * 1000
                    answer["completedAtMs"] = (start + 34) * 1000
                return {"data": [{"turnId": TURN, "item": i} for i in [answer, question]]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, *self.clocks}
        assert not {q.get("method") for q in self.frames} - READS - {"thread/unsubscribe"}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(
            q["currentAccountOnly"] and not q["archived"] and not q.get("cursor")
            for q in self.calls("thread/list")
        )
        assert self.failed == (2 if mode == "python" else 0)
        native = "thread/items/list" if mode == "python" else "thread/turns/list"
        reads = [q for q in self.calls(native) if q["threadId"] in self.clocks]
        assert {q["threadId"] for q in reads} == set(self.clocks)
        assert all(q["sortDirection"] == "desc" and not q.get("cursor") for q in reads)


if __name__ == "__main__":
    run_single(ClockTarget, "catalog_time_pair.mjs", __doc__)
