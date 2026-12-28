"""Interrupt one real read using a browser-side update notification only."""

from epoch_locator_pair import ControlledReader, run_reader


class Interrupted(ControlledReader):
    expected = ("gap",)

    async def step(self, name):
        assert name == "gap"
        await self.append(" recovered")


if __name__ == "__main__":
    run_reader(Interrupted, "interrupted_history_pair.mjs")
