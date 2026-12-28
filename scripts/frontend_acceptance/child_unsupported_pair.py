"""A synthetic App Server explicitly rejects the child-list method."""

import json
from plan_fixture import PlanTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class Unavailable(PlanTarget):
    def __init__(self, home):
        super().__init__(home)
        self.running = False

    async def handle(self, ws):
        # Preserve the ordinary fixture decoder and all other responses.
        class Restricted:
            send = staticmethod(ws.send)

            async def __aiter__(stream):
                async for raw in ws:
                    frame = json.loads(raw)
                    if frame.get("method") == "thread/list" and "ancestorThreadId" in frame.get("params", {}):
                        self.frames.append(frame)
                        await ws.send(
                            json.dumps(
                                {"id": frame["id"], "error": {"code": -32601, "message": "unsupported"}}
                            )
                        )
                    else:
                        yield raw

        await super().handle(Restricted())

    def verify(self, mode):
        self.verify_reads()
        requests = [p for p in self.calls("thread/list") if "ancestorThreadId" in p]
        assert len(requests) == (1 if mode == "python" else 0)
        assert all(p["ancestorThreadId"] == ACTIVE for p in requests)
        # Rust also indexes the authorized history thread. It is not a child.
        allowed = {ACTIVE, SAVED} if mode == "rust" else {ACTIVE}
        assert {p["threadId"] for p in self.calls("thread/turns/list")} <= allowed
        assert self.loaded == {ACTIVE}


if __name__ == "__main__":
    run_single(Unavailable, "child_unsupported_pair.mjs", __doc__)
