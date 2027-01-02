"""Verify compact keyboard shortcuts on a synthetic terminal with no executable sink."""

from terminal_probe import BrowserTerminal, run_probe


class Shortcuts(BrowserTerminal):
    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.slots and not self.ended
        assert self.sinks[0].count == 50 and self.sinks[0].total == 82


if __name__ == "__main__":
    run_probe(Shortcuts, "terminal_shortcuts_pair.mjs", __doc__)
