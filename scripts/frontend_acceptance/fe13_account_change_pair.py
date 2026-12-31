"""Exercise a real account/updated retirement and an explicit UI reconnect on a private target."""

from uuid import uuid4

from epoch_locator_pair import ControlledReader, run_reader
from rust_fixture import ACTIVE, eventually, success


class AccountSwitch(ControlledReader):
    require_item_clock = True
    expected = ("retire", "offline", "restored")

    async def step(self, name):
        async def status():
            return success(await self.api_client.get(self.api_path + "/status"))

        if name == "retire":
            assert len(self.auth) == 1 and (await status())["state"] == "online"
            self.account = "alpha-alternate"
            self.title = "reopened"
            self.text = "new paired message"
            await self.broadcast({"method": "account/updated", "params": {"reason": "login"}})

            async def retired():
                return (await status()).get("errorCode") == "codex_account_changed"

            await eventually(retired, 10)
            return

        path = self.api_path + "/threads/" + ACTIVE
        current = await status()
        if name == "offline":
            assert len(self.auth) == 1 and current["errorCode"] == "codex_account_changed"
            before = len(self.calls("thread/items/list"))
            reply = await self.api_client.get(path + "/transcript")
            assert reply.status_code in {409, 503} and "turns" not in reply.json()
            assert len(self.calls("thread/items/list")) == before
            return

        assert current["state"] == "online" and current["connectionEpoch"] != self.epoch
        assert len(self.auth) == 2 and self.account == "alpha-alternate"
        before = len(self.calls("thread/resume"))
        stale = await self.api_client.post(
            path + "/resume", json={"connectionEpoch": self.epoch, "operationId": str(uuid4())}
        )
        assert stale.status_code == 409 and stale.json().get("code") == "STALE_SCOPE"
        assert len(self.calls("thread/resume")) == before

    def verify(self, mode):
        super().verify(mode)
        assert len(self.auth) == 2 and not self.unexpected
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))


if __name__ == "__main__":
    run_reader(AccountSwitch, "fe13_account_change_pair.mjs")
