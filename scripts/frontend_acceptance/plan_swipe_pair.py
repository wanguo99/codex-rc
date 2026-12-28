"""Exercise a previously selected local swipe preference without saving account settings."""

from plan_fixture import PlanTarget
from rust_fixture import ACTIVE
from single_target import run_single


class SwipeTarget(PlanTarget):
    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE} and not self.calls("thread/goal/get")


if __name__ == "__main__":
    run_single(SwipeTarget, "plan_swipe_pair.mjs", __doc__)
