"""Use a disposable target's live version to request the pending index.

Run --case expired|forbidden|missing|partial|hidden. Never issue a decision.
"""

from interaction_pair import InteractionTarget
from rust_fixture import TURN
from task_fixture_pair import run_cases

CASES = ("expired", "forbidden", "missing", "partial", "hidden")


class Availability(InteractionTarget):
    def __init__(self, root, case):
        super().__init__(root)
        self.order = ("advance", "withdraw") if case == "expired" else ("advance", "again", "withdraw")

    async def stage(self, action):
        assert action == self.order[len(self.steps)] and not self.responses and self.pending["id"] == 42
        self.steps.append(action)
        if action == "withdraw":
            await self.resolve()
        else:
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={
                    "type": "agentMessage",
                    "id": "note-" + action,
                    "text": "Synthetic state change " + action,
                },
            )

    def verify(self, mode):
        self.verify_exchange(self.order, [])


if __name__ == "__main__":
    run_cases(Availability, "interaction_availability_pair.mjs", __doc__, CASES)
