"""Settings drafts while another synthetic client changes the thread. No approvals."""

import asyncio

from rust_fixture import ACTIVE, approval
from single_target import run_single
from status_controls_pair import StatusTarget

STAGES = (b"external\n", b"pending\n", b"resolved\n")
CHANGES = [
    {"threadId": ACTIVE, "model": "demo", "effort": "medium", "serviceTier": None},
    {"threadId": ACTIVE, "model": "demo-next", "effort": "medium", "serviceTier": "FaSt"},
    {"threadId": ACTIVE, "model": "limited", "serviceTier": None},
]


class PendingSettingsTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.settings["serviceTier"] = "PrIoRiTy"
        self.stages = []

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if (
                len(self.stages) >= len(STAGES)
                or line != STAGES[len(self.stages)]
                or self.calls("thread/settings/update")
                or self.responses
            ):
                self.unexpected.append("stage")
                return
            if line == STAGES[0]:
                self.settings.update(
                    model="demo-next",
                    effort="high",
                    serviceTier=None,
                    activePermissionProfile={"id": "fixture-next"},
                )
                await self.emit("thread/settings/updated", threadSettings=self.settings)
            elif line == STAGES[1]:
                self.pending = approval()
                self.pending["params"]["command"] = "Synthetic pending marker"
                await self.broadcast(self.pending)
            else:
                await self.resolve()
            self.stages.append(line)
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        if method == "thread/settings/update":
            calls = self.calls(method)
            if self.pending or tuple(self.stages) != STAGES or calls != CHANGES[: len(calls)]:
                self.unexpected.append(method)
                return {}
            self.settings.update({k: v for k, v in params.items() if k != "threadId"})
            await self.emit("thread/settings/updated", threadSettings=self.settings)
            return {}
        result = await super().rpc(ws, method, params)
        if method == "model/list":
            ids = ("FaSt", "priority") if params.get("cursor") else ("PrIoRiTy", "fast")
            result["data"][0]["serviceTiers"] = [{"id": key} for key in ids]
        return result

    def verify(self, mode):
        self.check_scope(mode, CHANGES if mode == "python" else [])
        assert tuple(self.stages) == (STAGES if mode == "python" else ())
        assert self.running
        if mode == "python":
            assert self.settings["activePermissionProfile"] == {"id": "fixture-next"}
            assert self.settings["model"] == "limited" and self.settings["serviceTier"] is None


if __name__ == "__main__":
    run_single(PendingSettingsTarget, "settings_pending_pair.mjs", __doc__)
