"""Check native revision, disconnect and re-verification in one mounted workspace."""

from epoch_locator_pair import ControlledReader, run_reader
from rust_fixture import eventually, question, success


class Changed(ControlledReader):
    expected = ("pending", "offline", "online")

    async def step(self, name):
        if name == "pending":
            self.pending = question()
            await self.broadcast(self.pending)
        elif name == "offline":
            gone = success(
                await self.api_client.post(
                    self.api_path + "/disconnect", json={"connectionEpoch": self.epoch}
                )
            )
            assert gone["manuallyDisconnected"]
            self.pending = None
        else:
            assert name == "online"
            view = success(
                await self.api_client.post(self.api_path + "/connect", json=self.enrollment()["credential"])
            )

            async def online():
                row = success(await self.api_client.get(self.api_path + "/status"))
                return row if row["state"] == "online" else None

            if view["state"] != "online":
                view = await eventually(online, 10)
            assert view["connectionEpoch"] and view["connectionEpoch"] != self.epoch
            self.epoch = view["connectionEpoch"]

    def verify(self, mode):
        super().verify(mode)
        assert len(self.auth) == 2
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))


if __name__ == "__main__":
    run_reader(Changed, "version_shift_pair.mjs")
