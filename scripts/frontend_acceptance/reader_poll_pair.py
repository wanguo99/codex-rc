"""Real ten-second workbench polling while one disposable tab withholds live snapshots."""

from plan_target import PlanTarget
from rust_fixture import ACTIVE
from single_target import run_single


class PollTarget(PlanTarget):
    def __init__(self, home):
        super().__init__(home)
        self.running = False

    def verify(self, mode):
        self.verify_reads()
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert any(p["threadId"] == ACTIVE for p in self.calls("thread/items/list"))


if __name__ == "__main__":
    run_single(PollTarget, "reader_poll_pair.mjs", __doc__)
