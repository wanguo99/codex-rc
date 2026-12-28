"""Feed inert generated display markers to xterm without opening a shell or a link."""

from terminal_probe import BrowserTerminal, run_probe


class Renderer(BrowserTerminal):
    kind = "persistent"
    phases = ("marker", "lines")

    async def advance(self, step):
        self.require(len(self.sinks) == 1 and not self.sinks[0].count)
        stream = self.sinks[0].stdout
        if step == "marker":
            # The terminal is isolated and the browser's clipboard is a stub.
            # No navigation or other interaction with any link is performed.
            stream.feed_data(b"\x1b]52;c;WA==\x07\x1b]8;;https://fixture.invalid/marker\x07AB\x1b]8;;\x07")
        else:
            stream.feed_data(b"\r\n" + b"R\r\n" * 5599 + b"TAIL")

    def finish_checks(self):
        assert len(self.links) == len(self.spaces) == len(self.sinks) == 1
        assert self.requests == [(0, False)] and set(self.slots) == {1} and not self.ended
        assert not self.sinks[0].count and self.sinks[0].sizes


if __name__ == "__main__":
    run_probe(Renderer, "terminal_renderer_pair.mjs", __doc__)
