"""Lost WSS, stale catalogue, and missed account preferences. No real SSH or updates."""

from epoch_locator_pair import ControlledReader, run_reader
from rust_fixture import ACTIVE, success


class Recovery(ControlledReader):
    expected = ("mute", "unmute")

    async def step(self, name):
        on = name == "mute"
        current = success(await self.api_client.get("appearance"))
        assert current["revision"] == (0 if on else 1)
        # The shared setup is a legacy write from a separate device. Where
        # the server includes modern menu data, also change one shortcut list.
        # A successful read cannot establish modern PUT parity.
        body = dict(
            theme="dark",
            chatWidth=90,
            statusFields=[],
            renderAllMessages=False,
            autoInteractionPopup=True,
            terminalPasteEnter=True,
            confirmSystemPaste=True,
            mutedSessions=[dict(target=self.api_path.split("/")[1], threadId=ACTIVE)] if on else [],
        )
        if not on and "sessionMenuActions" in current["settings"]:
            body["sessionMenuActions"] = ["mute", "copyId"]
        result = success(
            await self.api_client.put("appearance", json={"revision": current["revision"], "settings": body})
        )
        assert result["revision"] == current["revision"] + 1
        assert result["settings"]["mutedSessions"] == body["mutedSessions"]
        if on:
            await self.append(" during-gap")


if __name__ == "__main__":
    run_reader(Recovery, "recovery_reads_pair.mjs")
