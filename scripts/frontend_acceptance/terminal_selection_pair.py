"""Exercise xterm selections with generated line lengths. Only aggregate counters leave the browser."""

from terminal_probe import BrowserTerminal, run_probe


class Selection(BrowserTerminal):
    kind = "persistent"
    phases = ("sample", "append", "finish")

    async def advance(self, step):
        self.require(len(self.sinks) == 1 and not self.sinks[0].count)
        if step == "sample":
            data = bytes([88]) * 188 + bytes([13, 10]) + bytes([89]) * 3
        else:
            data = bytes([90 if step == "append" else 87]) * 2
        self.sinks[0].stdout.feed_data(data)

    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.ended and set(self.slots) == {1}
        assert self.sinks[0].count == self.sinks[0].total == 0


if __name__ == "__main__":
    run_probe(Selection, "terminal_selection_pair.mjs", __doc__)
