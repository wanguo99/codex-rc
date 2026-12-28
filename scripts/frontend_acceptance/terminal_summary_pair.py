"""Mix in-memory records on one authorized synthetic thread, then observe the real catalog."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import patch

from codex_rc.server.web import create_app
from terminal_probe import ACTIVE, BrowserTerminal, run_probe, terminal, terminal_status


class Summary(BrowserTerminal):
    kind = "persistent"
    phases = ("editing", "done", "mixed", "unknown")

    @asynccontextmanager
    async def listen(self):
        def linked(config):
            app = create_app(config)
            self.connections = app.state.connections
            return app

        self.read = asyncio.Event()
        self.continue_editing = asyncio.Event()
        with patch("terminal_probe.create_app", linked):
            async with super().listen():
                yield self

    async def discover(self, link, namespace):
        rows = await super().discover(link, namespace)
        if not rows or link is self.links[0]:
            return rows
        if link is self.links[1]:
            self.read.set()
            await asyncio.wait_for(self.continue_editing.wait(), 11)
            return rows
        self.require(len(self.links) == 3 and link is self.links[2])
        raise terminal.Refused("probe")

    async def foreground(self, managed, link):
        await super().foreground(managed, link)
        return "idle" if link is self.links[0] else "active"

    async def advance(self, step):
        if step == "editing":
            await asyncio.wait_for(self.read.wait(), 5)
        elif step == "done":
            self.require(len(self.links) == 2 and not self.links[1].closed)
            self.continue_editing.set()
        else:
            self.require(len(self.connections.active) == 1 and len(self.links) == 3)
            entry = next(iter(self.connections.active.values()))
            store = self.connections.thread_store
            scope = store.scope(entry)
            now = terminal_status.timestamp()

            # One current and three clearly synthetic catalog observations from
            # a second observer. Metadata only. No shell or remote activity.
            async def record(n, state, at, initial=False):
                instance = self.slots[n] if n == 1 else str(n) * 32
                self.require(
                    await store.save_terminal(
                        scope, ACTIVE, n, instance, state, at, expected_instance=None if initial else instance
                    )
                )

            if step == "mixed":
                await record(4, "ended", now - 220_000_000, True)
                await record(3, "unknown", now - 200_000_000, True)
                await record(2, "active", now - 180_000_000, True)
                await record(1, "active", now)
            else:
                await record(2, "ended", now)
                await record(1, "idle", now)

    def finish_checks(self):
        assert len(self.links) == 3 and len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.ended and not self.sinks[0].count
        assert self.continue_editing.is_set() and self.read.is_set()


if __name__ == "__main__":
    run_probe(Summary, "terminal_summary_pair.mjs", __doc__)
