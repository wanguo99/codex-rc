"""A four-slot in-memory inventory. FE9_EXISTING=1 exercises the alternate initial slot and unknown end."""

import asyncio
import os
from codex_rc.server.terminal import Refused
from rust_fixture import ACTIVE
from terminal_probe import BrowserTerminal, Counts, run_probe


class Slots(BrowserTerminal):
    kind = "persistent"
    phases = ("others", "end")
    alternate = os.environ.get("FE9_EXISTING") == "1"

    def __init__(self, home, enabled):
        super().__init__(home, enabled)
        self.release = asyncio.Event()
        self.pages = set()
        if enabled:
            start = 2 if self.alternate else 1
            self.slots[start] = str(start) * 32

    async def attach(self, link, body, cwd, windows, managed=None):
        self.require(link in self.links and not link.closed and not windows)
        self.require(body.threadId == ACTIVE and cwd == self.cwd and not body.defaultDirectory)
        self.require(managed is not None and 2 <= body.cols <= 500 and 1 <= body.rows <= 300)
        self.require(body.pageId not in self.pages)
        self.pages.add(body.pageId)
        slot = managed.slot
        self.require(body.slot in (0, slot))
        self.require(managed.existing == (slot in self.slots))
        if body.slot:
            self.require(body.instance == self.slots.get(slot))
        else:
            self.require(not self.requests and not body.instance and slot == min(self.slots))
        if managed.existing:
            self.require(managed.instance == self.slots[slot])
        else:
            self.require(slot == 3 and not self.alternate and not body.instance)
            self.slots[slot] = managed.instance
        self.requests.append((body.slot, bool(body.instance)))
        sink = Counts()
        self.sinks.append(sink)
        return sink, cwd, None

    async def advance(self, step):
        if step == "others":
            self.require(len(self.requests) == 1)
            for slot in (1, 3, 4) if self.alternate else (2, 4):
                self.slots[slot] = str(slot) * 32
        else:
            self.require(len(self.requests) == 4 and len(self.slots) == 4)
            self.release.set()

    async def foreground(self, managed, link):
        self.require(
            link in self.links and not link.closed and managed.instance == self.slots.get(managed.slot)
        )
        return "active" if managed.slot == 4 else "idle"

    async def finish(self, managed, link):
        self.require(
            link is self.links[-1]
            and not link.closed
            and managed.slot == 4
            and self.slots.get(4) == managed.instance
        )
        self.ended += 1
        await asyncio.wait_for(self.release.wait(), 8)
        if self.alternate:
            raise Refused("unknown")
        self.slots.pop(4)

    def finish_checks(self):
        assert len(self.spaces) == self.ended == 1 and len(self.links) == len(self.pages) == 4
        assert self.requests == (
            [(0, False), (1, True), (3, True), (4, True)]
            if self.alternate
            else [(0, False), (3, False), (2, True), (4, True)]
        )
        assert [s.count for s in self.sinks] == [0] * 4
        assert set(self.slots) == ({1, 2, 3, 4} if self.alternate else {1, 2, 3})


if __name__ == "__main__":
    run_probe(Slots, "terminal_slots_pair.mjs", __doc__)
