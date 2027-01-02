"""Recheck one in-memory attachment and one original receipt. Use PYTHONPATH=backend:scripts:tests."""

from codex_rc.goal_files import parse_reference
from goal_attachment_pair import Attached, LONG, FS
from single_target import run_single
from task_fixture_pair import update


class Review(Attached):
    def __init__(self, root):
        super().__init__(root, "review")
        self.rechecks = []

    async def rpc(self, ws, method, params):
        if method == "fs/readFile" and self.goal:
            # Keep the exact reference and update time. Only the post-read
            # native verification can carry both newer counters into H088.
            self.rechecks.append(dict(self.goal))
            self.goal.update(
                tokensUsed=self.goal["tokensUsed"] + 11, timeUsedSeconds=self.goal["timeUsedSeconds"] + 3
            )
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        if backend == "rust":
            return super().verify(backend)
        (ref,) = self.calls("thread/goal/set")
        reference = ref["objective"]
        self.verify_scope(backend, [update(objective=reference, status="paused")], FS)
        (path,) = self.files.files.keys()
        assert self.files.path(path).parent.name == parse_reference(self.files, reference)
        assert self.files.files[path] == LONG.encode()
        assert [p["path"] for p in self.calls("fs/writeFile")] == [path]
        assert len(self.calls("fs/createUniqueDirectory")) == 1
        assert [p["path"] for p in self.calls("fs/readFile")] == [path] * 3
        assert [(r["tokensUsed"], r["timeUsedSeconds"]) for r in self.rechecks] == [(31, 5), (42, 8)]
        assert all(r["objective"] == reference and r["updatedAt"] == 101 for r in self.rechecks)
        assert self.goal["tokensUsed"] == 53 and self.goal["timeUsedSeconds"] == 11


if __name__ == "__main__":
    run_single(Review, "goal_review_pair.mjs", __doc__)
