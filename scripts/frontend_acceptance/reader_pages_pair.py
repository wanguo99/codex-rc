"""Read seven synthetic turns over real paged HTTPS and pinned loopback SSH."""

from uuid import uuid4

from rust_fixture import ACTIVE, TURN
from single_target import run_single
from transcript_pair import ReaderTarget


class PagedTarget(ReaderTarget):
    preview = False

    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.finished = 0
        self.empty = 0
        self.positions = [None] + [str(uuid4()) for _ in range(6)]
        self.turns = [TURN] + [f"earlier-{n}" for n in range(1, 7)]

    async def rpc(self, ws, method, params):
        if params.get("threadId") == ACTIVE:
            if method == "thread/turns/list":
                index = self.positions.index(params.get("cursor"))
                # Both browsers have reached the last stored page. An explicit
                # jump now receives a valid yet empty newest-page refresh.
                if not index and self.finished >= 2:
                    self.empty += 1
                    return {"data": []}
                row = {"id": self.turns[index], "status": "completed", "itemsView": "notLoaded", "items": []}
                return {"data": [row], "nextCursor": self.positions[index + 1] if index < 6 else None}
            if method == "thread/items/list":
                index = self.turns.index(params["turnId"])
                if index == 6:
                    self.finished += 1
                text = f"Chapter {index}"
                if index >= 3:
                    text += "\n\n" + "\n\n".join(f"Chapter {index} part {n}" for n in range(38))
                item = {"id": f"paragraph-{index}", "type": "agentMessage", "text": text}
                return {"data": [{"turnId": self.turns[index], "item": item}]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        super().verify(mode)
        assert self.finished == 2 and self.empty >= 1
        turns = [p for p in self.calls("thread/turns/list") if p["threadId"] == ACTIVE]
        assert {p.get("cursor") for p in turns} == set(self.positions)
        assert all(
            p["sortDirection"] == "desc"
            and p["itemsView"] == "notLoaded"
            and (
                p["limit"] == 1
                or (mode == "python" and p["limit"] == 2 and p.get("cursor") == self.positions[1])
            )
            for p in turns
        )
        items = [p for p in self.calls("thread/items/list") if p["threadId"] == ACTIVE]
        assert {p["turnId"] for p in items} == set(self.turns)
        assert all(p["sortDirection"] == "desc" and p.get("deferImages") for p in items)
        assert not self.responses
        assert not {frame.get("method") for frame in self.frames} - {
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


if __name__ == "__main__":
    run_single(PagedTarget, "reader_pages_pair.mjs", __doc__)
