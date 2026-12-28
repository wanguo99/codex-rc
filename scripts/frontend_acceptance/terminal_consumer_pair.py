"""Real open/close boundaries with browser-only projections for impossible server messages."""

import asyncio

from terminal_probe import BrowserTerminal, run_probe, terminal


class Consumer(BrowserTerminal):
    kind = "persistent"
    phases = ("pending", "release")

    def __init__(self, home, enabled):
        super().__init__(home, enabled)
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def advance(self, step):
        if step == "pending":
            await asyncio.wait_for(self.started.wait(), 4)
        else:
            self.release.set()

    async def attach(self, link, body, cwd, windows, managed=None):
        if not self.started.is_set():
            self.require(managed and not managed.existing and not body.instance and body.slot == 0)
            self.started.set()
            await asyncio.wait_for(self.release.wait(), 12)
            raise terminal.Refused("connection")
        return await super().attach(link, body, cwd, windows, managed)

    def finish_checks(self):
        assert len(self.links) == 4 and len(self.sinks) == 3 and len(self.spaces) == 1
        assert self.requests == [(0, False), (1, True), (1, True)]
        assert set(self.slots) == {1} and not self.ended and not any(s.count for s in self.sinks)


if __name__ == "__main__":
    run_probe(Consumer, "terminal_consumer_pair.mjs", __doc__)
