"""Synthetic dual loaded threads. Restrict one manager or retire its disposable identity in memory."""

import asyncio
import os
from contextlib import asynccontextmanager
from unittest.mock import patch

from codex_rc.server.web import create_app
from terminal_inspect_pair import Delay
from terminal_probe import ACTIVE, SAVED, BrowserTerminal, Counts, run_probe


class Scope(BrowserTerminal):
    kind = "persistent"
    scenario = os.environ.get("FE9_SCOPE", "switch")
    dual = scenario != "epoch"
    late = False
    stages = ("hold",)
    phases = {
        "switch": ("hold", "started", "done", "deny"),
        "capacity": (),
        "epoch": ("hold", "started", "epoch", "done"),
    }[scenario]

    @asynccontextmanager
    async def listen(self):
        self.stores = {}
        self.threads = {}
        self.link_scope = {}
        self.phase = None
        self.received = asyncio.Event()
        self.delivered = asyncio.Event()

        def linked(config):
            app = create_app(config)
            self.connections = app.state.connections
            return Delay(app, self)

        with patch("terminal_probe.create_app", linked):
            async with super().listen():
                yield self

    async def discover(self, link, namespace):
        self.require(link in self.links and not link.closed)
        self.spaces.add(namespace)
        self.link_scope[link] = namespace
        table = self.stores.setdefault(namespace, {})
        if self.phase == "hold":
            self.slots = table
        return table.copy()

    async def attach(self, link, body, cwd, windows, managed=None):
        self.require(link in self.links and not link.closed and not windows and managed)
        self.require(body.threadId in self.initial and cwd == self.cwd and not body.defaultDirectory)
        self.require(not body.instance and body.slot in (0, managed.slot) and not managed.existing)
        namespace = self.link_scope[link]
        self.require(self.threads.setdefault(namespace, body.threadId) == body.threadId)
        self.require(managed.slot not in self.stores[namespace])
        self.stores[namespace][managed.slot] = managed.instance
        self.requests.append((body.threadId, body.slot))
        sink = Counts()
        self.sinks.append(sink)
        return sink, cwd, None

    async def foreground(self, managed, link):
        table = self.stores[self.link_scope[link]]
        self.require(not link.closed and table.get(managed.slot) == managed.instance)
        return "idle" if self.threads[self.link_scope[link]] == ACTIVE else "active"

    async def advance(self, step):
        if step == "done":
            # Account invalidation can remove the disposable entry before the
            # browser acknowledges cancellation. No live entry is then needed.
            await asyncio.wait_for(self.delivered.wait(), 4)
            if self.scenario == "epoch":
                self.require(self.retired.epoch != self.original)
            self.phase = None
            return
        self.require(len(self.connections.active) == 1)
        manager = next(iter(self.connections.active.values())).manager
        if step == "hold":
            self.phase = step
        elif step == "started":
            await asyncio.wait_for(self.received.wait(), 4)
        elif step == "deny":
            self.require(not manager.allowlist and manager.allowed(SAVED))
            manager.allowlist = frozenset({ACTIVE})
            self.require(not manager.allowed(SAVED) and manager.allowed(ACTIVE))
        elif step == "epoch":
            self.retired = manager
            self.original = old = manager.epoch
            self.require(manager.invalidate_account(old) and manager.epoch != old)

    def finish_checks(self):
        assert not self.phase and not self.ended and not any(s.count for s in self.sinks)
        if self.scenario == "capacity":
            assert self.requests == [(ACTIVE, n) for n in (0, 2, 3, 4)]
            assert len(self.links) == 4 and len(self.spaces) == 1
        elif self.scenario == "switch":
            assert self.requests == [(ACTIVE, 0), (SAVED, 0)]
            assert len(self.links) == 4 and len(self.spaces) == 2
            assert [self.threads[self.link_scope[link]] for link in self.links] == [
                ACTIVE,
                SAVED,
                SAVED,
                ACTIVE,
            ]
        else:
            assert self.requests == [(ACTIVE, 0)] and len(self.links) == 2 and len(self.spaces) == 1
            assert self.delivered.is_set()


if __name__ == "__main__":
    run_probe(Scope, "terminal_scope_pair.mjs", __doc__)
