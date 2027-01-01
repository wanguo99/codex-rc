"""Only one synthetic, fixed two-choice question, never an approval.

Use --case ready|lost|mismatch|unresolved|uncertain|recent|option.
"""

from interaction_pair import EXPECTED, InteractionTarget
from rust_fixture import question
from task_fixture_pair import run_cases

CASES = ("ready", "lost", "mismatch", "unresolved", "uncertain", "recent", "option")


class Receipt(InteractionTarget):
    def __init__(self, home, variant):
        super().__init__(home)
        self.expected = EXPECTED[1:] if variant in ("ready", "lost", "mismatch", "unresolved") else []
        self.order = ("retire", "ask") + (("received",) if self.expected else ()) + ("complete",)

    async def resolve(self):
        # Keep the genuine pending acknowledgment until the browser observes
        # its receipt and the test producer separately publishes resolution.
        assert self.expected and self.responses == self.expected and self.pending["id"] == "request-question"

    async def stage(self, action):
        assert action == self.order[len(self.steps)]
        self.steps.append(action)
        if action == "retire":
            assert self.pending["id"] == 42 and not self.responses
            await super().resolve()
        elif action == "ask":
            assert self.pending is None and not self.responses
            self.pending = question()
            await self.broadcast(self.pending)
        else:
            assert self.pending["id"] == "request-question" and self.responses == self.expected
            if action == "complete":
                await super().resolve()

    def verify(self, mode):
        self.verify_exchange(self.order, self.expected)


if __name__ == "__main__":
    run_cases(Receipt, "interaction_receipt_pair.mjs", __doc__, CASES)
