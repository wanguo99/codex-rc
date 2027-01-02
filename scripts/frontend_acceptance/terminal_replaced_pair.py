"""Model an external replacement, exit and loss of tmux support on one synthetic slot."""

from terminal_probe import BrowserTerminal, run_probe


class Replaced(BrowserTerminal):
    kind = "persistent"
    phases = ("replace", "ended", "unsupported")

    async def advance(self, step):
        self.require(set(self.slots) == {1} and len(self.steps) == len(self.sinks))
        if step == "replace":
            self.slots[1] = ("a" if self.slots[1] != "a" * 32 else "b") * 32
        elif step == "ended":
            self.slots.clear()
        elif step == "unsupported":
            # Retain the last known slot while discovery can no longer see tmux.
            self.simulation = "temporary"

    async def foreground(self, managed, link):
        if self.slots.get(managed.slot) != managed.instance:
            self.require(link in self.links and not link.closed)
            return "unknown"
        return await super().foreground(managed, link)

    def finish_checks(self):
        assert len(self.links) == 5 and len(self.sinks) == 4 and len(self.spaces) == 1
        assert self.requests == [(0, False), (1, True), (1, False), (1, False)] and not self.ended
        assert set(self.slots) == {1} and all(not sink.count for sink in self.sinks)


if __name__ == "__main__":
    run_probe(Replaced, "terminal_replaced_pair.mjs", __doc__)
