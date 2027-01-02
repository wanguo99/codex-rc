"""Check delayed preference reads and two real devices sharing an isolated account."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class RaceTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert self.calls("thread/list")
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        read_only = {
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
        assert not self.responses and not {frame.get("method") for frame in self.frames} - read_only


if __name__ == "__main__":
    run_single(RaceTarget, "preference_races_pair.mjs", __doc__)
