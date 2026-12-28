"""Retire a single temporary web session during an actual quota read."""

import asyncio

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget

STAGES = (b"tick\n",) * 3 + (b"held\n", b"release\n")


class RetirementTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.changed = 0

    def meta(self, thread):
        data = super().meta(thread)
        if thread == ACTIVE and self.changed:
            data["name"] = "alpha changed " + str(self.changed)
        return data

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if len(self.steps) >= len(STAGES) or line != STAGES[len(self.steps)]:
                self.unexpected.append("stage")
                return
            self.steps.append(line)
            if line == b"tick\n":
                self.changed += 1
                await self.emit("thread/name/updated", threadName=self.meta(ACTIVE)["name"])
            elif line == b"held\n":
                await asyncio.wait_for(self.started.wait(), 6)
            else:
                self.release.set()
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "account/rateLimits/read" and len(self.calls(method)) == 2:
            self.started.set()
            try:
                await asyncio.wait_for(self.release.wait(), 8)
            except TimeoutError:
                self.unexpected.append("quota timeout")
            result["rateLimits"]["primary"]["usedPercent"] = 91
        return result

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.account == "alpha" and all(frame.get("method") in READS for frame in self.frames)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        assert self.calls("account/rateLimits/read") == [{}] * (2 if mode == "python" else 0)
        assert tuple(self.steps) == (STAGES if mode == "python" else ())


if __name__ == "__main__":
    run_single(RetirementTarget, "quota_retirement_pair.mjs", __doc__)
