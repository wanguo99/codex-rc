"""Pair ordinary reading, history search and message preview against one isolated target."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single


class ReaderTarget(Target):
    preview = True
    require_item_clock = False

    def __init__(self, home):
        super().__init__(home, "alpha")

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == SAVED:
            # The catalogue can request bounded message-time metadata for an unloaded row.
            return {"data": []}
        if method == "thread/items/read":
            item = {"id": "answer", "type": "agentMessage", "text": self.text}
            return {"data": [{"turnId": TURN, "item": item}]}
        return await super().rpc(ws, method, params)

    def expected_reads(self, mode):
        return ["answer"] if self.preview and mode == "python" else []

    def verify(self, mode):
        assert self.calls("thread/items/read") == [
            {"threadId": ACTIVE, "turnId": TURN, "itemIds": [ident]} for ident in self.expected_reads(mode)
        ]
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        # Older Rust builds read one turn. Current builds use the four-item message-time page.
        item_clock = self.require_item_clock or mode == "python"
        turns = self.calls("thread/turns/list")
        assert any(params["threadId"] == ACTIVE for params in turns)
        for params in turns:
            if params["threadId"] != ACTIVE:
                assert mode == "rust" and not item_clock
                assert params == {
                    "threadId": SAVED,
                    "limit": 1,
                    "itemsView": "notLoaded",
                    "sortDirection": "desc",
                }
        assert any(p["threadId"] == ACTIVE for p in self.calls("thread/items/list"))
        for params in self.calls("thread/items/list"):
            if params["threadId"] != ACTIVE:
                assert item_clock
                assert params == {"threadId": SAVED, "sortDirection": "desc", "limit": 4, "deferImages": True}
        for frame in self.frames:
            method = frame.get("method", "")
            assert not method.startswith("turn/")
            assert method not in {"thread/start", "thread/delete", "thread/archive", "thread/name/set"}
            if method == "thread/resume":
                assert frame["params"]["threadId"] == ACTIVE


if __name__ == "__main__":
    run_single(ReaderTarget, "transcript_pair.mjs", __doc__)
