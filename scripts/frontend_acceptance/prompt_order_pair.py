"""Two synthetic devices reorder one private prompt library. No session writes."""

from single_target import run_single
from task_fixture_pair import TaskTarget


class PromptOrder(TaskTarget):
    def verify(self, backend):
        self.verify_scope(backend)
        assert not self.calls("thread/goal/get")


if __name__ == "__main__":
    run_single(PromptOrder, "prompt_order_pair.mjs", __doc__)
