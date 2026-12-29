"""Revision, retirement and one explicitly queued reply on a synthetic running turn."""

from base64 import urlsafe_b64encode
from unittest.mock import patch
from uuid import UUID

from interaction_async_answers_pair import AnswerTarget, expected
from interaction_pair import READS
from rust_fixture import TURN
from single_target import run_single

STEPS = ("topics", "changed", "retired", "delivery", "blocked", "release", "checked", "final")
UNAVAILABLE = ("topics", "unavailable", "final")
PROMPTS = {
    "topics": ("queued-revision", "Original queue?"),
    "changed": ("queued-revision", "Updated queue?"),
    "delivery": ("delivery", "Prompt delivery?"),
}


class DeliveryTarget(AnswerTarget):
    def __init__(self, home):
        super().__init__(home, False, False)
        self.names = ["release"]
        self.expected = [expected("delivery", 3)]

    async def stage(self, action):
        assert self.clients and not self.responses
        if action == "unavailable" or "unavailable" in self.steps:
            step = UNAVAILABLE[len(self.steps)]
        else:
            step = STEPS[len(self.steps)]
        if step == "checked":
            self.verify_messages()
            assert len(self.operations) == 1
            token = urlsafe_b64encode(UUID(self.operations[0]).bytes).decode().rstrip("=")
            assert action == "op-" + token
        else:
            assert action == step
        self.steps.append(step)
        if step in PROMPTS:
            item, title = PROMPTS[step]
            assert self.pending["id"] == 42 and not self.operations
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={
                    "type": "agentMessage",
                    "id": item,
                    "delivery": "async",
                    "text": "Synthetic queued " + step,
                    "questions": [{"title": title, "options": ["First", "Second"]}],
                },
            )
        elif step in {"release", "unavailable"}:
            assert self.pending["id"] == 42 and not self.operations
            await self.resolve()

    def verify(self, mode, *, require_delivery=False):
        legacy_rust = mode == "rust" and not require_delivery
        self.verify_messages()
        assert len(self.operations) == (0 if legacy_rust else 1)
        with patch("interaction_pair.READS", READS | {"turn/steer"}):
            self.verify_exchange(UNAVAILABLE if legacy_rust else STEPS, [])


if __name__ == "__main__":
    run_single(DeliveryTarget, "interaction_delivery_pair.mjs", __doc__)
