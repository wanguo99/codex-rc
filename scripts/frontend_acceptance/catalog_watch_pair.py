"""Shared discovery on a disposable SSH peer. Never issue a manual scan or a task."""

import asyncio
from uuid import uuid4

from plan_target import PlanTarget, READS
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

EXCLUDED = str(uuid4())


class WatchTarget(PlanTarget):
    sequence = ("one", "peer", "load", "loaded", "leave", "unloaded", "quiet", "again")

    def __init__(self, home):
        super().__init__(home)
        self.samples = {}

    def sample(self):
        return (len(self.calls("thread/loaded/list")), [q["threadId"] for q in self.calls("thread/resume")])

    async def advance(self, step):
        self.samples[step] = self.sample()
        if step == "load":
            self.loaded.update({SAVED, EXCLUDED})
            await self.broadcast({"method": "thread/started", "params": {"thread": {"id": SAVED}}})
        if step == "leave":
            self.loaded = {ACTIVE}
            await self.emit("thread/closed", threadId=SAVED)
        if step == "quiet":
            # The last WSS has closed. Give cleanup one beat, then observe an
            # entire normal 5 s discovery interval with no workbench clients.
            await asyncio.sleep(0.6)
            self.samples["before"] = self.sample()
            await asyncio.sleep(5.6)
            self.samples["after"] = self.sample()
            # Validate the quiet period before admitting a third client.
            assert self.samples["before"] == self.samples["after"]
            assert self.samples["after"][1] == [ACTIVE, SAVED]
            self.loaded = {SAVED}

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert tuple(self.observed) == self.sequence
        assert self.loaded == {SAVED} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert not {f.get("method") for f in self.frames} - READS
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert any(EXCLUDED in q.get("includedThreadIds", []) for q in self.calls("thread/list"))
        assert all(q["threadId"] != EXCLUDED for m in ("thread/read", "thread/resume") for q in self.calls(m))
        for key in ("one", "peer", "load"):
            assert self.samples[key][1] == [ACTIVE]
        for key in ("loaded", "leave", "unloaded", "quiet", "before", "after"):
            assert self.samples[key][1] == [ACTIVE, SAVED]
        assert self.samples["loaded"][0] > self.samples["load"][0]
        assert self.samples["again"][0] > self.samples["after"][0]
        assert self.samples["again"][1] == [ACTIVE, SAVED, SAVED]


if __name__ == "__main__":
    run_single(WatchTarget, "catalog_watch_pair.mjs", __doc__)
