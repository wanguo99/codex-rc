"""Verify the default-off gate or exercise service-side state changes with an in-memory PTY."""

from terminal_probe import BrowserTerminal, run_probe


class Status(BrowserTerminal):
    kind = "persistent"
    phases = ("active", "idle", "unknown", "warning", "expired")
    current = "idle"

    async def attach(self, *args, **kwargs):
        sink, _, _ = await super().attach(*args, **kwargs)
        return sink, "~", "目录不可访问"

    async def foreground(self, managed, link):
        await super().foreground(managed, link)
        return self.current

    async def advance(self, step):
        if step in ("active", "idle", "unknown"):
            self.current = step
        elif step == "warning":
            self.require(self.sinks[0].count == 0)
            self.offset += 1740
        elif step == "expired":
            self.require(self.sinks[0].count == self.sinks[0].total == 1)
            self.offset += 1800

    def finish_checks(self):
        assert len(self.links) == len(self.spaces) == len(self.sinks) == 1
        assert self.requests == [(0, False)] and not self.ended
        assert set(self.slots) == {1} and self.sinks[0].count == self.sinks[0].total == 1


if __name__ == "__main__":
    run_probe(Status, "terminal_status_pair.mjs", __doc__)
