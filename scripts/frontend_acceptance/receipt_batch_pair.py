"""Real H053/H054 on five temporary synthetic rows, with controlled browser delivery.

Only one archive batch is permitted. No restore, deletion or user task.
"""

from uuid import uuid4

from batch_pair import ArchiveTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import READS


class Batch(ArchiveTarget):
    def __init__(self, root):
        super().__init__(root)
        keys = [SAVED, *(str(uuid4()) for _ in range(4))]
        self.labels = {key: "paired " + str(n + 1) for n, key in enumerate(keys)}
        self.saved.update(keys)

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.labels:
            row["name"] = self.labels[thread]
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/archive":
            thread = params["threadId"]
            assert set(params) == {"threadId"} and thread in self.labels
            self.saved.remove(thread)
            self.archived.add(thread)
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected and not self.pending
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, *self.labels} - self.archived
        assert self.archived == (set(self.labels) if mode == "python" else set())
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert not {f.get("method") for f in self.frames} - READS - {"thread/archive", "thread/unsubscribe"}
        rows = self.calls("thread/archive")
        assert len(rows) == len(self.archived) and {r["threadId"] for r in rows} == self.archived


if __name__ == "__main__":
    run_single(Batch, "receipt_batch_pair.mjs", __doc__)
