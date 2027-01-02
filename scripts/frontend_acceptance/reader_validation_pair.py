"""Only one disposable page receives malformed copies of real paged transcript replies."""

from reader_pages_pair import PagedTarget
from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import READS
from transcript_pair import ReaderTarget


class ValidationTarget(PagedTarget):
    def verify(self, mode):
        ReaderTarget.verify(self, mode)
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert not self.responses and not self.unexpected
        assert {f.get("method") for f in self.frames} <= READS | {"thread/unsubscribe"}
        cursor = self.positions[3 if mode == "python" else 1]
        attempts = [
            p
            for p in self.calls("thread/turns/list")
            if p["threadId"] == ACTIVE and p.get("cursor") == cursor
        ]
        assert len(attempts) == 3


if __name__ == "__main__":
    run_single(ValidationTarget, "reader_validation_pair.mjs", __doc__)
