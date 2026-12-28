"""Observe synthetic async questions and close without answering or dispatching a native command."""

from interaction_pair import InteractionTarget
from rust_fixture import TURN
from single_target import run_single

STEPS = ("ready", "topics", "final")


class AsyncTarget(InteractionTarget):
    async def stage(self, action):
        assert action == STEPS[len(self.steps)]
        assert self.clients and not self.responses
        self.steps.append(action)
        if action == "ready":
            assert self.pending["id"] == 42
            await self.resolve()
            return
        assert self.pending is None
        if action == "topics":
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={
                    "type": "agentMessage",
                    "id": "async-set",
                    "delivery": "async",
                    "text": "Synthetic topics arrived",
                    "questions": [
                        {"title": f"Async prompt {i}?", "options": ["First", "Second"]} for i in range(1, 15)
                    ],
                },
            )

    def verify(self, mode):
        self.verify_exchange(STEPS, [])


if __name__ == "__main__":
    run_single(AsyncTarget, "interaction_async_pair.mjs", __doc__)
