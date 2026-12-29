"""Two synthetic cold rows, explicit archive and restore, no deletion or native resume."""

from uuid import uuid4

from batch_pair import ArchiveTarget
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single
from task_fixture_pair import READS

OTHER = str(uuid4())
COLD = {SAVED, OTHER}


class RoundTarget(ArchiveTarget):
    def __init__(self, home):
        super().__init__(home)
        self.saved.add(OTHER)
        self.version = 0

    def meta(self, thread):
        row = super().meta(thread)
        if thread == OTHER:
            row["name"] = "alpha reserve"
        return row

    async def rpc(self, ws, method, params):
        if method in {"thread/archive", "thread/unarchive"}:
            key = params["threadId"]
            assert set(params) == {"threadId"} and key in COLD
            taking = method == "thread/archive"
            source, dest = (self.saved, self.archived) if taking else (self.archived, self.saved)
            source.remove(key)
            dest.add(key)
            if key == SAVED:
                self.version += 1
            return {}
        if method == "thread/turns/list" and params["threadId"] == SAVED:
            return {"data": [{"id": TURN, "status": "completed", "itemsView": "notLoaded", "items": []}]}
        if method == "thread/items/list" and params["threadId"] in COLD:
            if params["threadId"] == OTHER:
                return {"data": []}
            item = {"type": "agentMessage", "id": "cold", "text": f"history snapshot {self.version}"}
            return {"data": [{"turnId": TURN, "item": item}]}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        current = mode == "python" or require_current
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, *COLD} and not self.archived
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert (
            not {f.get("method") for f in self.frames}
            - READS
            - {
                "thread/archive",
                "thread/unarchive",
                "thread/unsubscribe",
            }
        )
        for action in ("archive", "unarchive"):
            rows = self.calls("thread/" + action)
            assert len(rows) == (2 if current else 0)
            assert {q["threadId"] for q in rows} == (COLD if current else set())
        assert self.version == (2 if current else 0)


if __name__ == "__main__":
    run_single(RoundTarget, "catalog_batch_round_pair.mjs", __doc__)
