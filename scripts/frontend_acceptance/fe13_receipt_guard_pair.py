"""Recheck a single unknown input after a controlled denial in a disposable Python pair."""

import argparse
import asyncio
from pathlib import Path
import tempfile

from receipt_publication_pair import Publication
from receipt_targets_pair import run
from rust_fixture import ACTIVE, success


class Guard(Publication):
    def __init__(self, client, hosts, case):
        super().__init__(client, hosts, case)
        self.order = ("verify",)

    async def stage(self, action):
        assert action == "verify" and not self.steps
        self.verify_calls()
        operation = self.alpha.calls("turn/start")[0]["clientUserMessageId"]
        actual = success(await self.client.get(self.path + "/operations/" + operation))
        assert actual["operationId"] == operation and actual["action"] == "message"
        assert actual["targetId"] == self.targets["alpha"]["target"] and actual["threadId"] == ACTIVE
        assert actual["state"] == "unknown" and not actual["reviewed"]
        self.steps.append(action)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="guard-") as home:
        asyncio.run(run(Path(home), None, args.narrow, "guard", Guard, "fe13_receipt_guard_pair.mjs"))
