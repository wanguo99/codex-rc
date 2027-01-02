"""Drive additions and retirements of pending requests without answering any.

Run --case dock|inline|appearance. All events come from the temporary SSH fixture.
"""

from interaction_pair import InteractionTarget, revised
from rust_fixture import TURN
from task_fixture_pair import run_cases

CASES = ("dock", "inline", "appearance")
LIFE = ("noise", "add", "remove", "finish")
APPEAR = ("clear", "hidden", "retire", "visible", "end")


class Transitions(InteractionTarget):
    def __init__(self, home, case):
        super().__init__(home)
        self.order = APPEAR if case == "appearance" else LIFE

    async def stage(self, action):
        assert action == self.order[len(self.steps)] and self.clients and not self.responses
        self.steps.append(action)
        if action in {"clear", "retire", "end", "finish"}:
            assert (
                self.pending["id"]
                == {"clear": 42, "retire": "hidden", "end": "visible", "finish": "add"}[action]
            )
            await self.resolve()
        elif action == "noise":
            assert self.pending["id"] == 42
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={"type": "agentMessage", "id": "new-note", "text": "Synthetic update only."},
            )
        elif action == "remove":
            assert self.pending["id"] == "add"
            await self.emit("serverRequest/resolved", requestId=42)
        else:
            assert self.pending["id"] == 42 if action == "add" else self.pending is None
            self.pending = revised(f"Synthetic {action}?", action)
            await self.broadcast(self.pending)

    def verify(self, mode):
        self.verify_exchange(self.order, [])


if __name__ == "__main__":
    run_cases(Transitions, "interaction_transition_pair.mjs", __doc__, CASES)
