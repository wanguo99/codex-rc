"""Disconnect a real workspace subscription with synthetic pending state and a live activity."""

from epoch_locator_pair import ControlledReader, run_reader
from live_facets_pair import LiveFacets
from rust_fixture import question


class Panels(LiveFacets):
    expected = ("activity", "question", "resolved")

    async def step(self, name):
        if name == "activity":
            await super().step(name)
        elif name == "question":
            self.pending = question()
            await self.broadcast(self.pending)
        else:
            assert name == "resolved" and self.pending
            # A simulated native client resolves the prompt without a Web answer.
            await self.resolve()
            await self.append(" restored")

    def verify(self, mode):
        ControlledReader.verify(self, mode)
        assert not self.pending and not self.responses and not self.unexpected
        assert self.text == "alpha paired message restored"


if __name__ == "__main__":
    run_reader(Panels, "interrupted_panels_pair.mjs")
