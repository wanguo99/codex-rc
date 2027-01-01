"""Check outgoing preview retention and removal without sending any message."""

from epoch_locator_pair import ControlledReader, run_reader
from version_shift_pair import Changed


class Outgoing(Changed):
    expected = ("offline", "online", "gap", "prior", "offline", "online")

    async def step(self, name):
        if name in ("prior", "gap"):
            await self.emit("thread/status/changed", status={"type": "active", "activeFlags": []})
        else:
            await super().step(name)

    def verify(self, mode):
        ControlledReader.verify(self, mode)
        assert len(self.auth) == 3
        assert not self.responses and not self.unexpected
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))


if __name__ == "__main__":
    run_reader(Outgoing, "outgoing_epoch_pair.mjs")
