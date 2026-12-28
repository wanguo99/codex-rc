"""Read-only failed model lookup, explicit diagnostics recheck and partial search on synthetic SSH."""

import json

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single
from task_fixture_pair import READS


def search(params):
    return "cursor" in params and "turnId" not in params


class UnavailableTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.rejected = []

    def reject(self, method, params):
        if method == "model/list":
            return "models"
        if (
            method == "thread/list"
            and params.get("includedThreadIds") == [SAVED]
            and self.rejected == ["models"]
        ):
            return "inspection"
        if method == "thread/items/list" and search(params) and "query" not in self.rejected:
            return "query"

    async def handle(self, ws):
        class Restricted:
            send = staticmethod(ws.send)

            async def __aiter__(stream):
                async for raw in ws:
                    frame = json.loads(raw)
                    reason = self.reject(frame.get("method"), frame.get("params", {}))
                    if not reason:
                        yield raw
                        continue
                    self.frames.append(frame)
                    self.rejected.append(reason)
                    await ws.send(
                        json.dumps(
                            {"id": frame["id"], "error": {"code": -32000, "message": "synthetic unavailable"}}
                        )
                    )

        await super().handle(Restricted())

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            if "ancestorThreadId" in params or "attachedToThreadId" in params or params.get("searchTerm"):
                return {"data": []}
        if method == "thread/items/list":
            if search(params):
                item = {"type": "agentMessage", "id": "hit", "text": "quartz frost result"}
                return {"data": [{"turnId": TURN, "item": item}]}
            if params["threadId"] == SAVED:
                return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert (
            not {frame.get("method") for frame in self.frames} - READS - {"thread/unsubscribe", "model/list"}
        )
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert self.calls("model/list") == (
            [{"includeHidden": False, "limit": 100}] if mode == "python" else []
        )
        scans = [q for q in self.calls("thread/items/list") if search(q)]
        if mode == "python":
            assert self.rejected in (["models", "inspection"], ["models", "inspection", "query"])
            assert len([q for q in self.calls("thread/list") if q.get("includedThreadIds") == [SAVED]]) >= 2
            assert len(scans) == (2 if "query" in self.rejected else 0)
            if scans:
                assert {q["threadId"] for q in scans} == {ACTIVE, SAVED}
        else:
            assert not self.rejected and not scans


if __name__ == "__main__":
    run_single(UnavailableTarget, "catalog_unavailable_pair.mjs", __doc__, active_catalog=True)
