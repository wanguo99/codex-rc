"""Pause a new goal, then clear it without changing the synthetic transcript."""

from single_target import run_single
from task_fixture_pair import GoalTarget, update


class Manual(GoalTarget):
    def verify(self, backend):
        # Only the desktop flow replaces the objective with the keyboard.
        keyboard = (
            [
                update(status="active"),
                update(objective="合成回车重拟"),
                update(objective="合成空格重拟"),
            ]
            if self.calls("thread/queue/list")
            else []
        )
        self.verify_scope(backend, [update(objective="合成暂停目标", status="paused"), *keyboard, update()])
        if backend == "python":
            assert self.goal is None and len(self.calls("thread/queue/list")) == (2 if keyboard else 0)


if __name__ == "__main__":
    run_single(Manual, "goal_manual_pair.mjs", __doc__)
