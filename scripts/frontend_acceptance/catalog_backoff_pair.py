"""Observe real scan retries and a manual refresh queued behind an in-flight auto scan."""

import asyncio
import json
from time import monotonic

from plan_target import PlanTarget
from rust_fixture import ACTIVE
from single_target import run_single


def scan(method, params):
    # The ordinary directory projection also requests thread/loaded/list.
    # Only the scan follows it with a current-account lookup of the loaded set.
    return (
        method == "thread/list"
        and params.get("currentAccountOnly")
        and not params.get("archived")
        and params.get("includedThreadIds") == [ACTIVE]
        and params.get("limit") == 100
    )


class RetryTarget(PlanTarget):
    sequence = ("fault", "stable", "hold", "release", "done")

    def __init__(self, home):
        super().__init__(home)
        self.invalid = False
        self.failure_times = []
        self.first = asyncio.Event()
        self.last = asyncio.Event()
        self.holding = False
        self.held = asyncio.Event()
        self.pending = None
        self.overlap = False
        self.proved = False
        self.released = False

    async def signal_scan(self):
        await self.broadcast({"method": "thread/started", "params": {"thread": {"id": ACTIVE}}})

    async def advance(self, step):
        if step == "fault":
            self.invalid = True
            await self.signal_scan()
            await asyncio.wait_for(self.first.wait(), 6)
        if step == "stable":
            await asyncio.wait_for(self.last.wait(), 6)
            self.invalid = False
        if step == "hold":
            self.holding = True
            await self.signal_scan()
            await asyncio.wait_for(self.held.wait(), 6)
        if step == "release":
            # The native socket keeps reading while the first reply is held.
            # A second dispatch would be observable here despite the first wait.
            await asyncio.sleep(0.4)
            ws, ident = self.outstanding
            self.holding = False
            self.released = True
            await ws.send(json.dumps({"id": ident, "result": {"data": [self.meta(ACTIVE)]}}))

    async def handle(self, ws):
        class Wire:
            send = staticmethod(ws.send)

            async def __aiter__(stream):
                async for raw in ws:
                    f = json.loads(raw)
                    if scan(f.get("method"), f.get("params", {})):
                        if self.holding:
                            if self.held.is_set():
                                self.overlap = True
                            else:
                                self.frames.append(f)
                                self.outstanding = (ws, f["id"])
                                self.held.set()
                                continue
                        if self.released:
                            self.proved = True
                    yield raw

        await super().handle(Wire())

    async def rpc(self, ws, method, params):
        if scan(method, params) and self.invalid:
            self.failure_times.append(monotonic())
            self.first.set()
            if len(self.failure_times) == 6:
                self.last.set()
            return {"data": [None]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        if mode == "rust":
            assert self.observed == ["fault"]
            assert len(self.failure_times) == 1 and not self.held.is_set()
            self.sequence = self.sequence[:1]
        else:
            assert len(self.failure_times) == 6 and self.held.is_set(), (
                len(self.failure_times),
                self.held.is_set(),
            )
            gaps = [t - s for s, t in zip(self.failure_times, self.failure_times[1:])]
            assert all(
                expected - 0.01 <= delay <= expected + 3
                for delay, expected in zip(gaps, (1, 2, 5, 10, 20), strict=True)
            )
            assert self.proved and not self.holding and not self.overlap
        self.verify_reads()
        assert all(c == "/usr/bin/id -u" for c in self.commands)


if __name__ == "__main__":
    run_single(RetryTarget, "catalog_backoff_pair.mjs", __doc__)
