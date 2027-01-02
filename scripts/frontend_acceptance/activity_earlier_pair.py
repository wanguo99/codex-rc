"""Synthetic, read-only overlapping live execution pages and an isolated archived thread."""

from uuid import uuid4

from activity_history_pair import HistoryTarget
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single


class EarlierTarget(HistoryTarget):
    def __init__(self, home):
        super().__init__(home)
        self.archived = str(uuid4())

    def meta(self, thread):
        result = super().meta(thread)
        if thread == self.archived:
            result["name"] = "alpha archived"
        return result

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params["archived"]:
            selected = self.archived in params.get("includedThreadIds", [self.archived])
            return {"data": [self.meta(self.archived)] if selected else []}
        thread = params.get("threadId")
        if thread == self.archived and method == "thread/turns/list":
            row = {"id": "archived", "status": "completed", "itemsView": "notLoaded", "items": []}
            return {"data": [row] if "cursor" in params else []}
        if method == "thread/items/list" and params.get("turnId"):
            turn = params["turnId"]
            if thread == self.archived:
                summary = self.record("archived", 0)
                if not params.get("deferOutput"):
                    return {"data": [summary]}
                msg = {"type": "agentMessage", "id": "archive-1", "text": "Archived note"}
                summary["item"].pop("aggregatedOutput")
                summary["outputDeferred"] = True
                return {"data": [{"turnId": turn, "item": msg}, summary]}
            if thread == ACTIVE and not params.get("deferOutput"):
                page = self.activity(turn, params)
                if params.get("cursor") == "30" and self.attempts[turn, 30] == 2:
                    # A previous version of the first visible record. Keep its
                    # real ID but expect the newer visible copy to win.
                    prior = self.record(turn, 31)
                    prior["item"]["command"] = "Superseded note"
                    prior["item"]["aggregatedOutput"] = "Previous result"
                    page["data"][0] = prior
                return page
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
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
        archived = [q for q in self.calls("thread/list") if q.get("archived")]
        reads = [q for q in self.calls("thread/items/list") if q.get("turnId") and not q.get("deferOutput")]
        if mode == "rust" and not self.require_activity:
            assert not archived and not reads and not self.attempts
            return
        assert archived and self.attempts[TURN, 0] == 2
        assert self.attempts[TURN, 30] == 2 and self.attempts[TURN, 60] == 2
        assert all(q["deferImages"] and 0 < q["limit"] <= 16 and q["sortDirection"] == "desc" for q in reads)
        assert all(q["threadId"] == ACTIVE and q["turnId"] == TURN for q in reads[:-1])
        assert reads[-1]["threadId"] == self.archived and reads[-1]["turnId"] == "archived"


if __name__ == "__main__":
    run_single(EarlierTarget, "activity_earlier_pair.mjs", __doc__)
