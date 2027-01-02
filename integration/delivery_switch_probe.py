"""A: switch between two synthetic targets with the same thread ID during one Web request."""

import json
from unittest.mock import patch

from delivery_pair import Delivery, FIRST, LOST
from interaction_pair import InteractionTarget
import receipt_targets_pair as targets
from runtime_pair_targets import Scenario

CASES = tuple(
    f"{action}-{phase}" for action in ("start", "steer", "interrupt") for phase in ("before", "after")
)


class Device(Delivery):
    def __init__(self, home, label):
        super().__init__(home)
        self.account = self.title = label
        self.text = label + " paired message"


class Switch(Scenario):
    barrier = InteractionTarget.barrier

    def __init__(self, client, hosts, case):
        super().__init__(client, hosts)
        self.errors = []
        self.steps = []
        action, phase = case.split("-")
        self.expected = [] if action == "start" else [("turn/start", FIRST)]
        if phase == "after":
            text = {"start": FIRST, "steer": LOST, "interrupt": None}[action]
            self.expected.append(("turn/" + action, text))

    def verify_calls(self):
        running = bool(self.expected) and self.expected[-1][0] != "turn/interrupt"
        self.alpha.verify_delivery(self.expected, running=running)
        self.beta.verify_delivery([], running=False)

    async def stage(self, action):
        assert action == ("held", "switched", "returned")[len(self.steps)]
        self.verify_calls()
        self.steps.append(action)

    def verify(self):
        assert not self.errors and self.steps == ["held", "switched", "returned"]
        self.verify_calls()
        print(
            "NATIVE "
            + json.dumps({"first": [method for method, _ in self.expected], "second": [], "checks": 4})
        )


if __name__ == "__main__":
    with patch.object(targets, "DeviceTarget", Device):
        targets.run_targets(Switch, "delivery_switch_pair.mjs", __doc__, CASES)
