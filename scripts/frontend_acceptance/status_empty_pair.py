"""Empty native catalogs and controlled short reset intervals on a read-only target."""

import asyncio
from time import time

from rust_fixture import TURN
from single_target import run_single
from status_controls_pair import StatusTarget

SAMPLES = ((112000, 38500), (12000, 3000))


class EmptyTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.samples = []

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if line != b"usage\n" or len(self.samples) >= len(SAMPLES):
                self.unexpected.append("stage")
                return
            window, amount = SAMPLES[len(self.samples)]
            data = {
                "modelContextWindow": window,
                "last": {"totalTokens": amount},
                "total": {"totalTokens": 990000},
            }
            await self.emit("thread/tokenUsage/updated", turnId=TURN, tokenUsage=data)
            self.samples.append(data)
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method in ("model/list", "permissionProfile/list"):
            result["data"] = []
        if method == "account/rateLimits/read":
            now = int(time())
            result["rateLimits"]["primary"]["resetsAt"] = now + 198
            result["rateLimits"]["secondary"]["resetsAt"] = now + 45
        return result

    def verify(self, mode):
        self.check_scope(mode)
        assert len(self.samples) == (2 if mode == "python" else 0)
        if mode == "python":
            assert len(self.calls("model/list")) == 2
            assert len(self.calls("permissionProfile/list")) == 6


if __name__ == "__main__":
    run_single(EmptyTarget, "status_empty_pair.mjs", __doc__)
