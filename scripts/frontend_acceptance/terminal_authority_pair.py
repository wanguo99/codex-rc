"""Surface changed authority and transport loss during end using in-memory dependencies."""

import asyncio

from terminal_probe import BrowserTerminal, run_probe, terminal


class Authority(BrowserTerminal):
    kind = "persistent"
    phases = ("online", "detached", "ending", "release")

    def __init__(self, home, enabled):
        super().__init__(home, enabled)
        self.ending = asyncio.Event()
        self.release = asyncio.Event()
        self.refused = []

    async def advance(self, step):
        if step == "ending":
            await asyncio.wait_for(self.ending.wait(), 4)
        elif step == "release":
            self.require(self.ending.is_set())
            self.release.set()
        else:
            self.require(len(self.sinks) == len(self.steps))

    async def discover(self, link, namespace):
        rows = await super().discover(link, namespace)
        if len(self.steps) > len(self.refused):
            self.require(self.steps[-1] in ("online", "detached"))
            self.refused.append(self.links.index(link))
            raise terminal.Refused("changed")
        return rows

    async def finish(self, managed, link):
        self.require(link is self.links[-1] and not link.closed and not self.ending.is_set())
        self.require(managed.slot == 1 and self.slots.get(1) == managed.instance)
        self.ending.set()
        await asyncio.wait_for(self.release.wait(), 12)
        raise terminal.Refused("unknown")

    def finish_checks(self):
        assert len(self.links) == 4 and len(self.sinks) == 3 and len(self.spaces) == 1
        assert self.requests == [(0, False), (1, True), (1, True)] and self.refused == [0, 2]
        assert self.release.is_set() and set(self.slots) == {1} and not self.ended
        assert all(not s.count for s in self.sinks)


if __name__ == "__main__":
    run_probe(Authority, "terminal_authority_pair.mjs", __doc__)
