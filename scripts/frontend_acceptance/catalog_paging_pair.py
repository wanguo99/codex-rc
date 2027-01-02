"""Time out one real continuation, fail the next native lookup and rebuild the requested page depth."""

from uuid import uuid4
import json

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import READS


class PagedTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.tail = [str(uuid4()) for _ in range(5)]
        self.saved.update(self.tail)
        self.depths = {}
        self.attempts = []
        self.rejected = []

    def meta(self, thread):
        data = super().meta(thread)
        if thread in self.tail:
            data["name"] = f"alpha extra {self.tail.index(thread) + 1}"
        return data

    async def handle(self, ws):
        class Control:
            send = staticmethod(ws.send)

            async def __aiter__(stream):
                async for raw in ws:
                    frame = json.loads(raw)
                    params = frame.get("params", {})
                    if frame.get("method") == "thread/list" and params.get("cursor"):
                        token = params["cursor"]
                        self.attempts.append(token)
                        if len(self.attempts) == 2:
                            self.frames.append(frame)
                            self.rejected.append(token)
                            await ws.send(
                                json.dumps(
                                    {
                                        "id": frame["id"],
                                        "error": {"code": -32000, "message": "synthetic unavailable"},
                                    }
                                )
                            )
                            continue
                    yield raw

        await super().handle(Control())

    async def rpc(self, ws, method, params):
        if method == "thread/list" and "includedThreadIds" not in params:
            depth = self.depths[params["cursor"]] if params.get("cursor") else 1
            ids = [ACTIVE, SAVED, *self.tail[:2]] if depth == 1 else [self.tail[depth]]
            token = None
            if depth < 4:
                token = str(uuid4())
                self.depths[token] = depth + 1
            return {"data": [self.meta(k) for k in ids], "nextCursor": token}
        if method == "thread/items/list" and params["threadId"] != ACTIVE:
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED, *self.tail}
        assert not {frame.get("method") for frame in self.frames} - READS - {"thread/unsubscribe"}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert self.attempts[:3] == self.rejected * 3 and len(self.rejected) == 1
        assert all(t in self.depths for t in self.attempts)


if __name__ == "__main__":
    run_single(PagedTarget, "catalog_paging_pair.mjs", __doc__)
