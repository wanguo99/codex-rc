"""Disconnect and reconnect one disposable target while its previous usage read is in flight."""

import asyncio

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget


class EpochTarget(StatusTarget):
    def meta(self, thread):
        data = super().meta(thread)
        if self.steps and thread == ACTIVE:
            data["name"] = "alpha refreshed"
        return data

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if self.steps or line != b"tick\n":
                self.unexpected.append("stage")
                return
            self.steps.append(line)
            await self.emit("thread/name/updated", threadName=self.meta(ACTIVE)["name"])
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "account/rateLimits/read":
            idx = len(self.calls(method))
            if idx == 2:
                result["rateLimits"]["primary"]["usedPercent"] = 91
            if idx == 3:
                result["rateLimits"]["primary"]["usedPercent"] = 7
        return result

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.account == "alpha" and all(frame.get("method") in READS for frame in self.frames)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        assert self.calls("account/rateLimits/read") == ([{}] * 3 if mode == "python" else [])
        assert self.steps == ([b"tick\n"] if mode == "python" else [])


if __name__ == "__main__":
    run_single(EpochTarget, "quota_epoch_pair.mjs", __doc__)
