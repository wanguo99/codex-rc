"""Pair an older goal view and real versioned writes with one synthetic native thread."""

from single_target import run_single
from task_fixture_pair import GoalTarget, update


class Changes(GoalTarget):
    def verify(self, backend):
        self.verify_scope(
            backend,
            [
                update(objective="合成早期目标"),
                update(status="paused"),
                update(objective="合成编辑目标"),
                update(status="active"),
                update(objective="合成替换目标"),
                update(),
            ],
        )
        if backend == "python" or self.require_goals:
            assert not self.goal and self.calls("thread/queue/list")
            assert len(self.calls("thread/goal/get")) >= 12


if __name__ == "__main__":
    run_single(Changes, "goal_lifecycle_pair.mjs", __doc__)
