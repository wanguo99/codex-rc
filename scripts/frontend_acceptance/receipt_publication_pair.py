"""Read a late control snapshot or a controlled same-ID message result.

--case switch issues no native command. Other variants send only the synthetic
alpha message. No interrupted, repeated, or real-world turn is permitted.
"""

from delivery_pair import BEFORE
from receipt_targets_pair import IsolatedReceipts, run_targets

CASES = ("switch", "wrong", "earlier", "epoch", "guard")


class Publication(IsolatedReceipts):
    def __init__(self, client, hosts, case):
        super().__init__(client, hosts, case)
        self.order = ("offline", "rotate", "scan") if case == "epoch" else ()

    async def stage(self, action):
        if action != "scan":
            return await super().stage(action)
        assert self.order[len(self.steps)] == action
        self.steps.append(action)
        await self.beta.emit(
            "item/completed",
            turnId=BEFORE,
            item={"id": "scan", "type": "agentMessage", "text": "Synthetic marker."},
        )

    def verify_calls(self):
        original = [] if self.case == "switch" else [("turn/start", "alpha unanswered")]
        self.alpha.verify_delivery(original, running=False)
        self.beta.verify_delivery([], running=False)


if __name__ == "__main__":
    run_targets(Publication, "receipt_publication_pair.mjs", __doc__, CASES)
