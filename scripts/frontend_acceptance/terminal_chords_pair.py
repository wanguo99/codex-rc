"""Narrow-browser control-key checks with a simulated local input field and byte-only PTY."""

from terminal_probe import BrowserTerminal, run_probe


class Chords(BrowserTerminal):
    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.slots and not self.ended
        assert self.sinks[0].count == 116 and self.sinks[0].total == 122


if __name__ == "__main__":
    run_probe(Chords, "terminal_chords_pair.mjs", __doc__)
