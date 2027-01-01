"""Exercise real viewport changes and controlled visualViewport geometry on an isolated PTY."""

from terminal_probe import BrowserTerminal, run_probe


class Viewport(BrowserTerminal):
    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.ended and not self.slots
        assert self.sinks[0].sizes and not self.sinks[0].count


if __name__ == "__main__":
    run_probe(Viewport, "terminal_viewport_pair.mjs", __doc__)
