"""Check individual command-keyboard gestures with a non-executable, count-only sink."""

from terminal_probe import BrowserTerminal, run_probe


class Keys(BrowserTerminal):
    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.slots and not self.ended
        # 108 printable keys, 59 Ctrl cases minus two simulated clipboard reads,
        # plus Ctrl+space and Ctrl+plus outside the mapped control range.
        assert self.sinks[0].count == self.sinks[0].total == 167


if __name__ == "__main__":
    run_probe(Keys, "terminal_keys_pair.mjs", __doc__)
