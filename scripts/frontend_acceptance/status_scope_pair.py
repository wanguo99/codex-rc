"""Compare two selected threads with the same account, device, target and epoch."""

import asyncio

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget


class ScopeTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.loaded.add(SAVED)

    def meta(self, thread):
        result = super().meta(thread)
        if thread == SAVED:
            result.update(model="demo-next", effort="high", reasoningEffort="high")
        elif self.steps:
            result.update(name="alpha changed" if len(self.steps) == 1 else "alpha refreshed")
        return result

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if len(self.steps) >= 2 or line != b"tick\n":
                self.unexpected.append("stage")
                return
            self.steps.append(line)
            if len(self.steps) == 1:
                self.settings["model"] = "limited"
                await self.emit("thread/settings/updated", threadSettings=self.settings)
            await self.emit("thread/name/updated", threadName=self.meta(ACTIVE)["name"])
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("archived") is True:
            return {"data": []}
        result = await super().rpc(ws, method, params)
        if method == "thread/resume" and params["threadId"] == SAVED:
            result.update(model="demo-next", effort="high", reasoningEffort="high")
        if method == "account/rateLimits/read" and len(self.calls(method)) == 2:
            result["rateLimits"]["primary"]["usedPercent"] = 35
        return result

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.account == "alpha"
        assert all(frame.get("method") in READS for frame in self.frames)
        assert all(p["threadId"] in self.loaded for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        assert self.calls("account/rateLimits/read") == ([{}, {}] if mode == "python" else [])
        assert self.steps == ([b"tick\n", b"tick\n"] if mode == "python" else [])
        assert any(p["archived"] for p in self.calls("thread/list")) == (mode == "python")


if __name__ == "__main__":
    run_single(ScopeTarget, "status_scope_pair.mjs", __doc__)
