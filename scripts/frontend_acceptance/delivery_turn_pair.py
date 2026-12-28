"""Change synthetic turns while the primary browser is verifying a user action.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/delivery_turn_pair.py
Repeat with --case shifts|follow, --narrow or --rust-binary PATH embedding the same frontend.
"""

import asyncio
from contextlib import asynccontextmanager
import os
from unittest.mock import patch

from delivery_pair import FIRST, LOST, Delivery
from interaction_pair import InteractionTarget
from task_fixture_pair import run_cases

PEER = "paired peer"
STEPS = ("quick", "first", "ended", "next", "swap")


class Earlier(Delivery):
    async def emit(self, method, **params):
        # A same-turn input version in Python advances on the producer's
        # timestamp. Do not assume two untimed messages change that version.
        if method == "item/completed" and params["item"]["type"] == "userMessage":
            params["startedAtMs"] = 1_700_000_000_000 + len(self.items) * 1000
        await super().emit(method, **params)

    def verify(self, mode):
        expected = [("turn/start", FIRST), ("turn/steer", FIRST)]
        if mode == "python":
            expected.insert(1, ("turn/steer", PEER))
            expected.append(("turn/steer", LOST))
        self.verify_delivery(expected, running=True)


class NativeShifts(Delivery):
    """Only fixed fixture transitions. Never accept a command from the browser."""

    barrier = InteractionTarget.barrier

    def __init__(self, root):
        super().__init__(root)
        self.steps = []
        self.errors = []
        self.current = None

    @asynccontextmanager
    async def listen(self):
        pipe = self.root / "steps.sock"
        async with super().listen(), await asyncio.start_unix_server(self.barrier, path=pipe, limit=32):
            pipe.chmod(0o600)
            with patch.dict(os.environ, {"RC_TEST_INTERACTION_PIPE": str(pipe)}):
                yield self

    async def begin(self, key):
        assert not self.running
        self.current = key
        self.running = True
        await self.emit("turn/started", turn={"id": key, "status": "inProgress", "items": []})
        await self.emit(
            "item/completed",
            turnId=key,
            item={
                "id": "peer-" + key,
                "type": "userMessage",
                "content": [{"type": "text", "text": "synthetic peer " + key}],
            },
        )

    async def finish(self):
        assert self.current and self.running
        self.running = False
        await self.emit("turn/completed", turn={"id": self.current, "status": "completed", "items": []})
        self.current = None

    async def stage(self, action):
        assert action == STEPS[len(self.steps)] and self.clients and not self.responses
        self.steps.append(action)
        if action in ("ended", "swap"):
            await self.finish()
        if action != "ended":
            await self.begin(action)
        if action == "quick":
            await self.finish()

    def verify(self, mode):
        assert tuple(self.steps) == STEPS and not self.errors and self.current == "swap"
        self.verify_delivery([], running=True)


def factory(root, case):
    return (NativeShifts if case == "shifts" else Earlier)(root)


if __name__ == "__main__":
    run_cases(factory, "delivery_turn_pair.mjs", __doc__, ("shifts", "follow"))
