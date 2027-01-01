"""An unsent draft and a failed explicit recovery on two disposable targets.

Use --case retry|switch|late-error|late-success with optional --narrow or --rust-binary PATH. No user
messages or interaction responses may be sent by the browser in this test.
"""

from delivery_pair import BEFORE
from receipt_targets_pair import IsolatedReceipts, run_targets


class Notice(IsolatedReceipts):
    def __init__(self, client, hosts, case):
        super().__init__(client, hosts, case)
        self.order = ("offline", "rotate", "scan")

    def verify_calls(self):
        for host in self.hosts:
            host.verify_delivery([], running=False)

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


if __name__ == "__main__":
    run_targets(Notice, "draft_notice_pair.mjs", __doc__, ("retry", "switch", "late-error", "late-success"))
