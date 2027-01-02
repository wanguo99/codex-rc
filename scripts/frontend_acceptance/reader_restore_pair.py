"""Three synthetic devices: save a deep anchor, interrupt lookup, supersede it by scrolling."""

from reader_pages_pair import PagedTarget
from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import READS
from transcript_pair import ReaderTarget


class RestoringTarget(PagedTarget):
    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "thread/items/list" and params["threadId"] == ACTIVE:
            index = self.turns.index(params["turnId"])
            result["data"][0]["item"]["text"] = "\n\n".join(f"Page {index} paragraph {n}" for n in range(45))
        return result

    def verify(self, mode):
        ReaderTarget.verify(self, mode)
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert not {f.get("method") for f in self.frames} - READS - {"thread/unsubscribe"}
        assert self.finished == 0 and not self.empty
        index = 1 if mode == "rust" else 3
        assert sum(p.get("cursor") == self.positions[index] for p in self.calls("thread/turns/list")) >= 3
        assert all(p.get("cursor") in self.positions[:5] for p in self.calls("thread/turns/list"))


if __name__ == "__main__":
    run_single(RestoringTarget, "reader_restore_pair.mjs", __doc__)
