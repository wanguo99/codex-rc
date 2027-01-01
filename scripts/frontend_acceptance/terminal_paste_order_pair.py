"""Check async clipboard completion, cancel and keyboard sequencing with only browser stubs."""

from terminal_probe import BrowserTerminal, run_probe


class PasteOrder(BrowserTerminal):
    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.ended and not self.slots
        # Newest button paste plus enter, direct paste, one typed character.
        # Compact mode also accepts one deferred Ctrl+v after layout-only changes.
        s = self.sinks[0]
        assert (s.count, s.total) in ((4, 4), (5, 5))


if __name__ == "__main__":
    run_probe(PasteOrder, "terminal_paste_order_pair.mjs", __doc__)
