"""Exercise slot selection and workbench logout over a persistent then temporary synthetic peer."""

import asyncio

from terminal_probe import ACTIVE, BrowserTerminal, Counts, run_probe


class Lifetime(BrowserTerminal):
    kind = "persistent"
    phases = ("ready", "idle", "ended", "temporary")

    def __init__(self, home, enabled):
        super().__init__(home, enabled)
        self.ready = asyncio.Event()
        self.status = asyncio.Event()
        if enabled:
            self.slots[2] = "2" * 32

    async def attach(self, link, body, cwd, windows, managed=None):
        if not managed:
            return await super().attach(link, body, cwd, windows, managed)
        self.require(link in self.links and not link.closed and not windows)
        self.require(body.threadId == ACTIVE and cwd == self.cwd and not body.defaultDirectory)
        self.require(body.slot == 0 and not body.instance and managed.slot == 2)
        self.require(managed.existing and managed.instance == self.slots[2])
        self.requests.append((body.slot, False))
        sink = Counts()
        self.sinks.append(sink)
        await asyncio.wait_for(self.ready.wait(), 12)
        return sink, cwd, None

    async def foreground(self, managed, link):
        self.require(link in self.links and not link.closed and managed.slot == 2)
        await asyncio.wait_for(self.status.wait(), 12)
        return "idle" if self.slots else "unknown"

    async def advance(self, step):
        if step == "ready":
            self.ready.set()
        elif step == "idle":
            self.status.set()
        elif step == "ended":
            self.slots.clear()
        else:
            self.require(not self.slots)
            self.simulation = "temporary"

    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == 3 and len(self.spaces) == 1
        assert self.requests == [(0, False), (2, False), (0, False)]
        assert not self.slots and not self.ended and not any(s.count for s in self.sinks)


if __name__ == "__main__":
    run_probe(Lifetime, "terminal_lifetime_pair.mjs", __doc__)
