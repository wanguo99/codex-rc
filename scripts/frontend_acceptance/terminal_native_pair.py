"""Exercise synthetic native field edits and IME ordering against isolated WebSocket handling."""

from terminal_probe import BrowserTerminal, run_probe


class Native(BrowserTerminal):
    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.slots and not self.ended
        # 1 plain, 2 committed, 4 text edits, 12 pending text + control pairs.
        assert self.sinks[0].count == 31 and self.sinks[0].total == 48


if __name__ == "__main__":
    run_probe(Native, "terminal_native_pair.mjs", __doc__)
