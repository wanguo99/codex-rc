"""Check explicit history resume and rename on synthetic, isolated SSH peers."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class HistoryTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.renamed = False

    def meta(self, thread):
        row = super().meta(thread)
        if thread == ACTIVE and self.renamed:
            row["name"] = "renamed sample"
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/name/set":
            assert params == {"threadId": ACTIVE, "name": "renamed sample"}
            assert not self.renamed
            self.renamed = True
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE, SAVED} and self.saved == self.loaded
        assert [q["threadId"] for q in self.calls("thread/resume")].count(SAVED) == 1
        assert self.renamed == (mode == "python")
        assert len(self.calls("thread/name/set")) == int(self.renamed)
        assert all(
            not frame.get("method", "").startswith("turn/")
            and frame.get("method") not in {"thread/start", "thread/delete", "thread/archive"}
            for frame in self.frames
        )


if __name__ == "__main__":
    run_single(HistoryTarget, "lifecycle_pair.mjs", __doc__)
