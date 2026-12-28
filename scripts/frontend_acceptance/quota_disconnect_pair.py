"""Disconnect only the synthetic workspace stream, then expire its temporary cookie."""

import asyncio

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget


class QuotaStreamTarget(StatusTarget):
    def meta(self, thread):
        meta = super().meta(thread)
        if thread == ACTIVE and len(self.steps) == 1:
            meta["name"] = "alpha refreshed"
        return meta

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if line != b"tick\n" or len(self.steps) >= 2:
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
            n = len(self.calls(method))
            if n >= 3:
                return {
                    "rateLimitsByLimitId": {
                        "empty": {"limitName": "Empty quota group"},
                        "fresh": {"limitName": "New quota group", "primary": {"usedPercent": 7}},
                    }
                }
            result["rateLimits"]["limitName"] = "Quota fixture before" if n == 1 else "Quota fixture late"
            if n == 2:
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
        assert self.calls("account/rateLimits/read") == [{}] * (3 if mode == "python" else 0)
        assert self.steps == [b"tick\n"] * (2 if mode == "python" else 0)


if __name__ == "__main__":
    run_single(QuotaStreamTarget, "quota_disconnect_pair.mjs", __doc__)
