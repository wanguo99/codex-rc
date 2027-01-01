"""Check desktop plan-window keyboard geometry on one isolated, read-only target."""

from single_target import run_single
from task_fixture_pair import TaskTarget


class PlanKeys(TaskTarget):
    def verify(self, mode):
        self.verify_scope(mode)


if __name__ == "__main__":
    run_single(PlanKeys, "fe13_plan_keyboard_pair.mjs", __doc__)
