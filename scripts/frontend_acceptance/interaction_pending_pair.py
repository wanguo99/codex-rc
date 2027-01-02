"""Hold one native synthetic rejection unconfirmed. No process, tool or file operation."""

import asyncio

from interaction_pair import InteractionTarget
from single_target import run_single

STEPS = ("inspection", "waiting", "release", "final")
EXPECTED = [{"id": 42, "result": {"decision": "decline"}}]


class PendingTarget(InteractionTarget):
    def __init__(self, home):
        super().__init__(home)
        self.received = asyncio.Event()

    async def resolve(self):
        # The native side records receipt without sending serverRequest/resolved.
        # Only the explicit release below is allowed to produce that event.
        self.received.set()

    async def stage(self, action):
        assert action == STEPS[len(self.steps)] and self.clients
        self.steps.append(action)
        if action == "inspection":
            assert self.pending["id"] == 42 and not self.received.is_set() and not self.responses
            return
        await asyncio.wait_for(self.received.wait(), 3)
        assert self.responses == EXPECTED
        if action == "final":
            assert self.pending is None
            return
        assert self.pending["id"] == 42
        if action == "release":
            await super().resolve()

    def verify(self, mode):
        self.verify_exchange(STEPS, EXPECTED)


if __name__ == "__main__":
    run_single(PendingTarget, "interaction_pending_pair.mjs", __doc__)
