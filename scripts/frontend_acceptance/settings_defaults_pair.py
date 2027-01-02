"""Exercise omitted and stale effort and tier values on a synthetic target."""

import asyncio

from rust_fixture import ACTIVE
from single_target import run_single
from status_controls_pair import StatusTarget

CHANGES = [
    {"threadId": ACTIVE, "model": "demo", "serviceTier": None},
    {"threadId": ACTIVE, "model": "limited"},
    {"threadId": ACTIVE, "model": "demo", "effort": "high"},
    {"threadId": ACTIVE, "model": "demo-next"},
    {"threadId": ACTIVE, "model": "demo-next", "effort": "low"},
]


class DefaultsTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.settings.update(model=None, effort=None)
        self.restored = False

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if (
                line != b"defaults\n"
                or self.restored
                or self.calls("thread/settings/update")
                or len(self.calls("model/list")) != 2
            ):
                self.unexpected.append("stage")
                return
            self.restored = True
            self.settings.update(model="demo", serviceTier="PrIoRiTy")
            await self.emit("thread/settings/updated", threadSettings=self.settings)
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        if method == "thread/settings/update":
            writes = self.calls(method)
            if not self.restored or writes != CHANGES[: len(writes)]:
                self.unexpected.append(method)
                return {}
            # Omitted fields preserve their previous values on this target.
            self.settings.update({k: v for k, v in params.items() if k != "threadId"})
            await self.emit("thread/settings/updated", threadSettings=self.settings)
            return {}
        result = await super().rpc(ws, method, params)
        if method == "model/list":
            if params.get("cursor"):
                result["data"][0]["supportedReasoningEfforts"] = [{"reasoningEffort": "low"}]
                result["data"][-1].pop("supportedReasoningEfforts")
            else:
                result["data"][0].pop("serviceTiers")
        return result

    def verify(self, mode):
        self.check_scope(mode, CHANGES if mode == "python" else [])
        assert self.restored == (mode == "python")
        if self.restored:
            assert self.settings["model"] == "demo-next" and self.settings["effort"] == "low"
            assert self.settings["serviceTier"] is None


if __name__ == "__main__":
    run_single(DefaultsTarget, "settings_defaults_pair.mjs", __doc__)
