"""Interrupt only the test client's WSS or log out during a bounded read retry.

No response, acknowledgement, or turn is ever accepted by this fixture.
"""

from interaction_pair import InteractionTarget, revised
from rust_fixture import TURN
from task_fixture_pair import run_cases

CASES = ("dock", "inline", "older", "logout")


class Reconnect(InteractionTarget):
    def __init__(self, home, variant):
        super().__init__(home)
        self.order = ("retire", "note")
        if variant in {"older", "logout"}:
            self.order += ("advance",)
        self.order += ("finish",)

    async def stage(self, action):
        assert self.order[len(self.steps)] == action and not self.responses
        self.steps.append(action)
        if action == "note":
            assert self.pending is None
            self.pending = revised("Reconnect draft?", "fresh-note")
            self.pending["params"]["questions"][0].update(isOther=True, options=[])
            await self.broadcast(self.pending)
        elif action == "advance":
            assert self.pending["id"] == "fresh-note"
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={"type": "agentMessage", "id": "advance", "text": "Synthetic revision."},
            )
        else:
            assert self.pending["id"] == (42 if action == "retire" else "fresh-note")
            await self.resolve()

    def verify(self, _mode):
        self.verify_exchange(self.order, [])


if __name__ == "__main__":
    run_cases(Reconnect, "interaction_reconnect_pair.mjs", __doc__, CASES)
