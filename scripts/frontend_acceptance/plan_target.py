"""Isolated plan fixtures. The driver may replay only each subclass's fixed sequence."""

import asyncio
from contextlib import asynccontextmanager
import os
from unittest.mock import patch

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED

READS = {
    "initialize",
    "initialized",
    "account/read",
    "account/rateLimits/read",
    "thread/loaded/list",
    "thread/list",
    "thread/read",
    "thread/resume",
    "thread/turns/list",
    "thread/items/list",
    "thread/unsubscribe",
    "thread/goal/get",
    "collaborationMode/list",
}


class PlanTarget(Target):
    sequence = ()

    def __init__(self, home):
        super().__init__(home, "alpha")
        self.observed = []

    @asynccontextmanager
    async def listen(self):
        # This private loopback fixture has no browser route for native events.
        path = self.root / "sequence.sock"
        async with super().listen(), await asyncio.start_unix_server(self.notify, path=path):
            with patch.dict(os.environ, {"RC_STAGE_FIXTURE_SOCKET": str(path)}):
                yield self

    async def notify(self, reader, writer):
        try:
            step = (await asyncio.wait_for(reader.readline(), 5)).decode().strip()
            if not self.sequence[len(self.observed) :] or step != self.sequence[len(self.observed)]:
                return
            self.observed.append(step)
            await self.advance(step)
            writer.write(b"+")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def advance(self, step):
        raise AssertionError("No synthetic update scheduled")

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == SAVED:
            return {"data": []}
        if method == "thread/goal/get":
            return {"goal": None}
        if method == "collaborationMode/list":
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify_reads(self, extra=()):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.saved == {ACTIVE, SAVED} and self.loaded <= {ACTIVE}
        assert tuple(self.observed) == self.sequence
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/goal/get"))
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert not self.responses and not self.unexpected
        assert {f.get("method") for f in self.frames} <= READS.union(extra)
