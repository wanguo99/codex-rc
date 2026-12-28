"""Old close version, changed synthetic question and delayed receipt. No native reply permitted."""

from interaction_pair import InteractionTarget
from rust_fixture import TURN
from single_target import run_single

STEPS = ("ready", "original", "revised", "restored", "latest", "final")


class DismissalTarget(InteractionTarget):
    def meta(self, thread):
        # Real Python service signs dismissVersion but not an answer version
        # when the synthetic origin does not allow ordinary direct input.
        return {**super().meta(thread), "canAcceptDirectInput": False}

    async def stage(self, action):
        assert action == STEPS[len(self.steps)] and self.clients and not self.responses
        self.steps.append(action)
        if action == "ready":
            assert self.pending["id"] == 42
            await self.resolve()
            return
        assert self.pending is None
        if action != "final":
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={
                    "type": "agentMessage",
                    "id": "stable-async-question",
                    "delivery": "async",
                    "text": "Synthetic item " + action,
                    "questions": [{"title": "Prompt " + action + "?", "options": ["First", "Second"]}],
                },
            )

    def verify(self, mode):
        self.verify_exchange(STEPS, [])


if __name__ == "__main__":
    run_single(DismissalTarget, "interaction_dismissal_pair.mjs", __doc__)
