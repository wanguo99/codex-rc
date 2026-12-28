"""Replay a question, edit its body, then explicitly resolve and reuse the native ID."""

from interaction_forms_pair import form
from interaction_pair import InteractionTarget
from single_target import run_single

STEPS = ("ready", "original", "identical", "changed", "reuse", "cancel", "final")


class RevisionTarget(InteractionTarget):
    async def stage(self, action):
        assert action == STEPS[len(self.steps)] and self.clients and not self.responses
        self.steps.append(action)
        if action == "ready":
            assert self.pending["id"] == 42
            await self.resolve()
        elif action == "original":
            assert self.pending is None
            self.pending = form("version")
            await self.broadcast(self.pending)
        elif action in {"identical", "changed"}:
            assert self.pending == form("version")
            self.pending = form("version", action == "changed")
            await self.broadcast(self.pending)
            # Both clients seeing this ordered delta proves that the same
            # synthetic stream progressed beyond the preceding request.
            await self.append(" " + action)
        elif action == "reuse":
            assert self.pending == form("version", True)
            await self.resolve()
            self.pending = form("version")
            self.pending["params"]["questions"][1]["question"] = "Fresh after resolution?"
            await self.broadcast(self.pending)
            await self.append(" reused")
        elif action == "cancel":
            assert (
                self.pending["id"] == "version"
                and self.pending["params"]["questions"][1]["question"] == "Fresh after resolution?"
            )
            await self.resolve()
        else:
            assert self.pending is None

    def verify(self, mode):
        self.verify_exchange(STEPS, [])
        assert self.text == "alpha paired message identical changed reused"


if __name__ == "__main__":
    run_single(RevisionTarget, "interaction_revision_pair.mjs", __doc__)
