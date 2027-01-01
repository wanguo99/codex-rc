"""Exercise a synthetic async question held by a separate, unanswered approval."""

from interaction_pair import InteractionTarget
from rust_fixture import TURN
from single_target import run_single

STEPS = ("topics", "queued", "release", "final")


class QueueTarget(InteractionTarget):
    async def stage(self, action):
        assert action == STEPS[len(self.steps)]
        assert self.clients and not self.responses
        self.steps.append(action)
        if action == "final":
            assert self.pending is None
            return
        assert self.pending["id"] == 42
        if action == "topics":
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={
                    "type": "agentMessage",
                    "id": "async-blocked",
                    "delivery": "async",
                    "text": "Synthetic queued prompt arrived",
                    "questions": [{"title": "Deferred prompt?", "options": ["First", "Second"]}],
                },
            )
        if action == "release":
            await self.resolve()

    def verify(self, mode):
        self.verify_exchange(STEPS, [])


if __name__ == "__main__":
    run_single(QueueTarget, "interaction_queue_pair.mjs", __doc__)
