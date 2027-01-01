"""Read pending detail through a delayed genuine GET. Never arm a decision.

Run --case expand|move|empty. The synthetic producer withdraws its sole item.
"""

from interaction_pair import InteractionTarget
from task_fixture_pair import run_cases


class Focus(InteractionTarget):
    async def stage(self, action):
        assert action == "retire" and self.pending["id"] == 42 and not self.responses
        self.steps.append(action)
        await self.resolve()

    def verify(self, mode):
        self.verify_exchange(("retire",), [])


if __name__ == "__main__":
    run_cases(lambda home, _: Focus(home), "interaction_focus_pair.mjs", __doc__, ("expand", "move", "empty"))
