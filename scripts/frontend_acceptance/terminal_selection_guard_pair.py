"""Generated rows only, with a disposable clipboard object and an in-memory terminal."""

from terminal_probe import BrowserTerminal, run_probe


class SelectionGuard(BrowserTerminal):
    kind = "persistent"
    phases = ("sample",)

    async def advance(self, step):
        self.require(len(self.sinks) == 1 and not self.sinks[0].count)
        self.sinks[0].stdout.feed_data(b"XY  \r\nZ   \r\n")

    def finish_checks(self):
        assert len(self.links) == len(self.spaces) == len(self.sinks) == 1
        assert self.requests == [(0, False)] and set(self.slots) == {1} and not self.ended
        assert not self.sinks[0].count


if __name__ == "__main__":
    run_probe(SelectionGuard, "terminal_selection_guard_pair.mjs", __doc__)
