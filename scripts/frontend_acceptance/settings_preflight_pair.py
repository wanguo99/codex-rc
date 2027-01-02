"""Introduce an unverified wait flag during each settings preflight. Never approve or write."""

import asyncio

from rust_fixture import ACTIVE
from single_target import run_single
from status_controls_pair import StatusTarget


STAGES = (b"model\n", b"clear\n", b"policy\n", b"finish\n")


class PreflightTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.stages = []
        self.flags = []

    def meta(self, thread):
        data = super().meta(thread)
        if thread == ACTIVE:
            data["status"] = {"type": "active", "activeFlags": self.flags}
        return data

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if len(self.stages) >= len(STAGES) or line != STAGES[len(self.stages)]:
                self.unexpected.append("stage")
                return
            self.flags = ["waitingOnUserInput"] if line in (STAGES[0], STAGES[2]) else []
            self.stages.append(line)
            await self.emit("thread/status/changed", status=self.meta(ACTIVE)["status"])
            # Ordered notification on the same stream, for the browser barrier.
            await self.append(" delta" + str(len(self.stages)))
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    def verify(self, mode):
        self.check_scope(mode)
        assert not self.flags
        assert tuple(self.stages) == (STAGES if mode == "python" else ())


if __name__ == "__main__":
    run_single(PreflightTarget, "settings_preflight_pair.mjs", __doc__)
