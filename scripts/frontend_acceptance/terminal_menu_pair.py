"""Read-only inventory, keyboard and gesture checks. The final restriction is a controlled projection."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import patch
from codex_rc.server.web import create_app
from terminal_probe import BrowserTerminal, run_probe


class Menu(BrowserTerminal):
    kind = "persistent"
    phases = ("background", "inspect", "restricted")
    restricted = False

    @asynccontextmanager
    async def listen(self):
        def linked(config):
            app = create_app(config)
            self.connections = app.state.connections
            return app

        self.background = asyncio.Event()
        self.inspect_gate = asyncio.Event()
        with patch("terminal_probe.create_app", linked):
            async with super().listen():
                yield self

    async def advance(self, step):
        if step == "background":
            self.background.set()
        elif step == "inspect":
            self.inspect_gate.set()
        else:
            self.require(len(self.links) in (2, 3) and len(self.connections.active) == 1)
            # A normal control-only target does not project slots. Tighten the
            # isolated catalog flag after a permitted inventory to test stale UI.
            entry = next(iter(self.connections.active.values()))
            self.require(not entry.terminal_restricted)
            entry.terminal_restricted = True
            self.restricted = True

    async def connect(self, binding, credential):
        self.require(not self.restricted)
        return await super().connect(binding, credential)

    async def discover(self, link, namespace):
        rows = await super().discover(link, namespace)
        if rows:
            if link is self.links[0]:
                await asyncio.wait_for(self.background.wait(), 9)
            elif link is self.links[1]:
                await asyncio.wait_for(self.inspect_gate.wait(), 9)
        return rows

    async def foreground(self, managed, link):
        await super().foreground(managed, link)
        return "active" if self.background.is_set() and not self.inspect_gate.is_set() else "idle"

    def finish_checks(self):
        assert self.restricted and len(self.spaces) == 1 and len(self.links) in (2, 3)
        assert set(self.slots) == {1} and self.requests == [(0, False)]
        assert len(self.sinks) == 1 and not self.ended and self.sinks[0].count == 0


if __name__ == "__main__":
    run_probe(Menu, "terminal_menu_pair.mjs", __doc__)
