"""Only a disposable Python app may notify its own workbench. No update is installed."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import patch

from plan_target import PlanTarget
from rust_fixture import ACTIVE
import runtime_pair_targets
from single_target import run_single


class ReaderUpdateTarget(PlanTarget):
    sequence = ("next",)

    def __init__(self, home):
        super().__init__(home)
        self.running = True
        self.text = "First checkpoint"

        self.announced = False

    @asynccontextmanager
    async def listen(self):
        create = runtime_pair_targets.create_app

        def capture(config):
            app = create(config)
            self.sequence = ("next", "notify")
            self.notify_app = app.state.announce_update
            return app

        # Keep the real event sender and the real authenticated WebSocket.
        # Capturing the local app changes neither the routes nor the process.
        with patch.object(runtime_pair_targets, "create_app", capture):
            async with super().listen():
                yield self

    async def advance(self, step):
        if step == "next":
            await self.append(" since update")
        if step == "notify":
            await asyncio.wait_for(self.notify_app(), 5)
            self.announced = True

    def verify(self, mode):
        self.verify_reads()
        assert self.announced == (mode == "python")
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert any(p["threadId"] == ACTIVE for p in self.calls("thread/items/list"))


if __name__ == "__main__":
    run_single(ReaderUpdateTarget, "reader_update_pair.mjs", __doc__)
