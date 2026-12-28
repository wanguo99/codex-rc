"""Delay only synthetic ASGI inspection replies, retaining the normal server and authenticated browser."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from unittest.mock import patch

from codex_rc.server.web import create_app
from terminal_probe import ACTIVE, BrowserTerminal, run_probe, terminal, terminal_status


class Delay:
    """Hold a read-only reply after the app's own 15-second request processing."""

    def __init__(self, app, host):
        self.state = app.state
        self.app = app
        self.host = host

    async def __call__(self, scope, receive, send):
        h = self.host
        if scope.get("path") != "/api/v2/terminal" or not h.phase:
            return await self.app(scope, receive, send)
        stage = h.phase
        h.require(stage in h.stages and not h.received.is_set())
        reply = []

        async def intercept(msg):
            if msg["type"] == "websocket.accept":
                return await send(msg)
            if msg["type"] == "websocket.send":
                h.require("text" in msg)
                data = json.loads(msg["text"])
                if h.late:
                    h.require(data == {"type": "error", "code": "probe"})
                else:
                    h.require(data["type"] == "inventory" and len(data["slots"]) == 1)
                    h.require(data["slots"][0]["instance"] == h.slots[1])
            else:
                h.require(msg["type"] == "websocket.close")
            reply.append(msg)

        await self.app(scope, receive, intercept)
        h.require([msg["type"] for msg in reply] == ["websocket.send", "websocket.close"])
        h.received.set()
        if h.late:
            await asyncio.wait_for(h.release.wait(), 40)
            for msg in reply:
                await send(msg)
        else:
            event = await asyncio.wait_for(receive(), 25)
            h.require(event["type"] == "websocket.disconnect")
        h.delivered.set()


class Inspect(BrowserTerminal):
    kind = "persistent"
    late = os.environ.get("FE9_OBSERVATION") == "late"
    stages = ("active", "ended") if late else ("close", "plan", "rename", "timeout")
    phases = tuple(word for stage in stages for word in (stage, "started", "done"))

    @asynccontextmanager
    async def listen(self):
        def linked(config):
            app = create_app(config)
            self.connections = app.state.connections
            return Delay(app, self)

        self.phase = None
        with patch("terminal_probe.create_app", linked):
            async with super().listen():
                yield self

    async def advance(self, step):
        if step in self.stages:
            self.require(not self.phase and len(self.sinks) == 1 and set(self.slots) == {1})
            self.phase = step
            self.received = asyncio.Event()
            self.delivered = asyncio.Event()
            self.release = asyncio.Event()
        elif step == "started":
            await asyncio.wait_for(self.received.wait(), 4)
            if self.late:
                # A different simulated observer updates the isolated catalog.
                self.require(len(self.connections.active) == 1)
                entry = next(iter(self.connections.active.values()))
                store = self.connections.thread_store
                self.require(
                    await store.save_terminal(
                        store.scope(entry),
                        ACTIVE,
                        1,
                        self.slots[1],
                        self.phase,
                        terminal_status.timestamp(),
                        expected_instance=self.slots[1],
                    )
                )
        else:
            self.release.set()
            await asyncio.wait_for(self.delivered.wait(), 4)
            self.phase = None

    async def discover(self, link, namespace):
        rows = await super().discover(link, namespace)
        if link is not self.links[0] and self.late:
            raise terminal.Refused("probe")
        return rows

    async def foreground(self, managed, link):
        await super().foreground(managed, link)
        # Do not advance the catalog timestamp for the withheld inspection.
        return "idle" if link is self.links[0] else "unknown"

    def finish_checks(self):
        assert len(self.links) == len(self.stages) + 1 and len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.ended and not self.sinks[0].count
        assert not self.phase and set(self.slots) == {1}


if __name__ == "__main__":
    run_probe(Inspect, "terminal_inspect_pair.mjs", __doc__)
