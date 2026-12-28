"""Check terminal flow control, complete framing and resize delivery without storing bytes."""

import asyncio

from terminal_probe import BrowserTerminal, run_probe


class Flow(BrowserTerminal):
    phases = ("ready", "mouse", "restore", "done")

    def __init__(self, home, enabled):
        super().__init__(home, enabled)
        self.gate = asyncio.Event()

    async def attach(self, *args, **kwargs):
        result = await super().attach(*args, **kwargs)
        await asyncio.wait_for(self.gate.wait(), 12)
        return result

    async def advance(self, step):
        self.require(len(self.sinks) == 1)
        sink = self.sinks[0]
        if step == "ready":
            self.require(not sink.count and not sink.sizes)
            self.gate.set()
        elif step == "mouse":
            self.desktop = bool(sink.count)
            if self.desktop:
                self.require((sink.count, sink.total) == (3, 7))
                sink.stdout.feed_data(b"\x1b[?1000h")
        elif step == "restore":
            if self.desktop:
                self.require((sink.count, sink.total) == (5, 19))
                sink.stdout.feed_data(b"\x1b[?1000l")
        elif step == "done":
            self.require(sink.sizes and sink.total == (32788 if self.desktop else 32769))

    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.slots and not self.ended
        s = self.sinks[0]
        assert s.sizes and (s.count, s.total) == ((7, 32788) if self.desktop else (2, 32769))


if __name__ == "__main__":
    run_probe(Flow, "terminal_flow_pair.mjs", __doc__)
