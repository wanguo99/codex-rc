"""Inspect input disposal after temporary-target authority and binding changes.

Run --case revision|binding|permission|session|epoch, optionally --narrow.
No permission or transport is changed outside the ephemeral service.
"""

from delivery_pair import BEFORE
from receipt_targets_pair import IsolatedReceipts, run_targets
from rust_fixture import success

ORDERS = {
    "revision": ("rename",),
    "binding": ("rename",),
    "permission": ("hide", "show", "offline", "rotate", "scan"),
    "session": (),
    "epoch": ("offline", "rotate", "scan"),
}


class InputScope(IsolatedReceipts):
    def __init__(self, client, hosts, case):
        super().__init__(client, hosts, case)
        self.order = ORDERS[case]

    async def stage(self, action):
        assert self.order[len(self.steps)] == action
        self.steps.append(action)
        self.verify_calls()
        if action == "rename":
            before = success(await self.client.get("targets"))["items"]
            prior = next(t for t in before if t["id"] == self.targets["alpha"]["target"])
            view = success(
                await self.client.patch(
                    self.path, json={"label": "alpha revised", "expectedRevision": prior["configRevision"]}
                )
            )
            assert view["label"] == "alpha revised" and view["configRevision"] == prior["configRevision"] + 1
            assert view["id"] == prior["id"] and view["connectionState"] == "online"
            if self.case == "binding":
                return
        elif action in {"offline", "rotate"}:
            await self.perform(action)
            return
        # Advance a second target to prompt a real catalogue read, independently
        # from the first target's selected thread and command-control queries.
        await self.beta.emit(
            "item/completed",
            turnId=BEFORE,
            item={"id": "notice-" + action, "type": "agentMessage", "text": "Synthetic sibling marker."},
        )


if __name__ == "__main__":
    run_targets(InputScope, "delivery_scope_pair.mjs", __doc__, tuple(ORDERS))
