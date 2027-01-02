"""A stale synthetic catalogue row, then expiration of this disposable browser session only."""

from reader_pages_pair import PagedTarget
from rust_fixture import SAVED
from single_target import run_single
from task_fixture_pair import READS
from transcript_pair import ReaderTarget


class MissingTarget(PagedTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("includedThreadIds") == [SAVED]:
            assert params["currentAccountOnly"] and not params["archived"]
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        ReaderTarget.verify(self, mode)
        assert any(p.get("includedThreadIds") == [SAVED] for p in self.calls("thread/list"))
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert not {f.get("method") for f in self.frames} - READS - {"thread/unsubscribe"}
        assert all(p.get("cursor") in self.positions[:3] for p in self.calls("thread/turns/list"))


if __name__ == "__main__":
    run_single(MissingTarget, "reader_loss_pair.mjs", __doc__)
