"""Change a synthetic permission label after a read with no current profile."""

import asyncio

from rust_fixture import ACTIVE
from single_target import run_single
from status_controls_pair import StatusTarget


CHANGES = [
    {"threadId": ACTIVE, "permissions": "fixture-current"},
    {"threadId": ACTIVE, "permissions": "fixture-other"},
]
STAGES = (
    (b"current\n", "fixture-current", 0),
    (b"clear\n", None, 1),
    (b"restore\n", "fixture-current", 1),
    (b"change\n", "fixture-next", 1),
)


class ProfileTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.settings.pop("activePermissionProfile")
        self.stage = 0

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if self.stage >= len(STAGES):
                self.unexpected.append("extra stage")
                return
            expected, profile, completed = STAGES[self.stage]
            if line != expected or self.calls("thread/settings/update") != CHANGES[:completed]:
                self.unexpected.append("stage")
                return
            self.stage += 1
            self.settings["activePermissionProfile"] = {"id": profile} if profile else None
            await self.emit("thread/settings/updated", threadSettings=self.settings)
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        if method == "thread/settings/update":
            calls = self.calls(method)
            if calls != CHANGES[: len(calls)] or (len(calls), self.stage) not in ((1, 1), (2, 4)):
                self.unexpected.append(method)
                return {}
            self.settings["activePermissionProfile"] = {"id": params["permissions"]}
            await self.emit("thread/settings/updated", threadSettings=self.settings)
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        self.check_scope(mode, CHANGES if mode == "python" else [])
        assert self.stage == (4 if mode == "python" else 0)
        if mode == "python":
            assert self.settings["activePermissionProfile"] == {"id": "fixture-other"}
            assert len(self.calls("permissionProfile/list")) == 8


if __name__ == "__main__":
    run_single(ProfileTarget, "settings_profile_pair.mjs", __doc__)
