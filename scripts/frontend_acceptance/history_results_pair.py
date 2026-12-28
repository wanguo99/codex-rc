"""Read synthetic search hits and cancel old item previews through the actual service."""

from rust_fixture import ACTIVE, TURN
from single_target import run_single
from transcript_pair import ReaderTarget

TEXT = {
    "passage": "paired long " + ("part " * 6200) + "end",
    "related": "paired second, only tagged",
    "longest": "paired length " + ("x" * 100001),
    "older": "paired earlier",
}


def entry(key):
    return {"turnId": TURN, "item": {"id": key, "type": "agentMessage", "text": TEXT[key]}}


class SearchTarget(ReaderTarget):
    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.queries = []

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == ACTIVE and not params.get("turnId"):
            cursor = params.get("cursor")
            self.queries.append(cursor)
            if cursor is None:
                return {"data": [entry(k) for k in ("passage", "related", "longest")], "nextCursor": "prior"}
            if self.queries.count("prior") == 1:
                return {"data": [], "nextCursor": "prior"}
            return {"data": [entry("related"), entry("older")]}
        if method == "thread/items/read":
            (key,) = params["itemIds"]
            if key == "related" and self.calls(method).count(params) == 1:
                return {"data": []}
            return {"data": [entry(key)]}
        return await super().rpc(ws, method, params)

    def expected_reads(self, mode):
        return (
            ["passage", "passage", "related", "related", "longest", "older", "longest", "passage"]
            if mode == "python"
            else []
        )

    def verify(self, mode):
        super().verify(mode)
        assert self.queries == ([None, "prior", "prior", None] if mode == "python" else [])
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
    run_single(SearchTarget, "history_results_pair.mjs", __doc__)
