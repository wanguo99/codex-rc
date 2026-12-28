"""Two synthetic history rows and one manual resume per same-device tab."""

from uuid import uuid4

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import READS


class LocalReceipts(Target):
    def __init__(self, root):
        super().__init__(root, "alpha")
        self.other = str(uuid4())
        self.saved.add(self.other)

    def meta(self, thread):
        row = super().meta(thread)
        return {**row, "name": "peer history"} if thread == self.other else row

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.saved == self.loaded == {ACTIVE, SAVED, self.other}
        assert all(frame.get("method") in READS for frame in self.frames)
        assert [p["threadId"] for p in self.calls("thread/resume") if p["threadId"] != ACTIVE] == [
            self.other,
            SAVED,
        ]


if __name__ == "__main__":
    run_single(LocalReceipts, "receipt_origin_pair.mjs", __doc__)
