"""Consumer-only same-epoch projections. Replace slots only in the isolated in-memory fake."""

from terminal_probe import BrowserTerminal, run_probe


class Binding(BrowserTerminal):
    kind = "persistent"
    phases = ("fresh",)

    async def advance(self, step):
        self.require(len(self.links) == 1 and set(self.slots) == {1})
        self.previous = self.slots[1]
        # At this point the browser has already closed the obsolete pane.
        self.slots.clear()

    def finish_checks(self):
        assert self.requests == [(0, False), (0, False)] and len(self.links) == 2
        assert len(self.spaces) == 1 and len(self.sinks) == 2 and not self.ended
        assert self.slots[1] != self.previous and not any(s.count for s in self.sinks)


if __name__ == "__main__":
    run_probe(Binding, "terminal_binding_pair.mjs", __doc__)
