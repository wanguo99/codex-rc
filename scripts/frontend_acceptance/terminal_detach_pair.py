"""Exercise late connection, legacy open and explicit fallback in an isolated Python bridge."""

import asyncio
from codex_rc.server.terminal import Refused
from terminal_probe import BrowserTerminal, run_probe


class Detach(BrowserTerminal):
    phases = ("release",)

    def __init__(self, home, enabled):
        super().__init__(home, enabled)
        self.release = asyncio.Event()
        self.fallback = False
        self.refused = False

    async def advance(self, step):
        self.require(step == "release" and len(self.sinks) == 1)
        self.release.set()

    async def attach(self, link, body, cwd, windows, managed=None):
        self.require(not managed and not body.instance)
        if body.defaultDirectory:
            self.require(self.refused and not self.fallback and body.slot == 0)
            self.fallback = True
            # Check the same original scope and dimensions before emulating the fallback.
            sink, _, _ = await super().attach(
                link, body.model_copy(update={"defaultDirectory": False}), cwd, windows
            )
            return sink, "~", None
        if len(self.sinks) == 2:
            self.require(not self.refused and body.slot == 0)
            self.refused = True
            raise Refused("directory")
        result = await super().attach(link, body, cwd, windows)
        if len(self.sinks) == 1:
            await asyncio.wait_for(self.release.wait(), 10)
        return result

    def finish_checks(self):
        assert len(self.links) == 4 and len(self.spaces) == 1 and self.refused and self.fallback
        assert self.requests == [(0, False), (None, False), (0, False)]
        assert not self.slots and not self.ended and len(self.sinks) == 3
        assert all(s.count == s.total == 0 for s in self.sinks)


if __name__ == "__main__":
    run_probe(Detach, "terminal_detach_pair.mjs", __doc__)
