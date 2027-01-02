"""Exercise compact slot controls, scroll regions and read-only snapshots with generated markers."""

from terminal_probe import ACTIVE, BrowserTerminal, Counts, run_probe


class Controls(BrowserTerminal):
    kind = "persistent"
    phases = ("choose", "sample")

    async def attach(self, link, body, cwd, windows, managed=None):
        self.require(link in self.links and not link.closed and not windows and managed)
        self.require(body.threadId == ACTIVE and cwd == self.cwd and not body.defaultDirectory)
        self.require(managed.slot == len(self.sinks) + 1)
        if not self.sinks:
            self.require(body.slot == 0 and not body.instance and not managed.existing)
            self.slots[1] = managed.instance
        else:
            self.require(managed.existing and body.slot == managed.slot)
            self.require(body.instance == managed.instance == self.slots[managed.slot])
        self.requests.append((body.slot, bool(body.instance)))
        sink = Counts()
        self.sinks.append(sink)
        return sink, "/" + "fixture/" * 38, None

    async def advance(self, step):
        if step == "choose":
            self.require(set(self.slots) == {1} and len(self.sinks) == 1)
            for n in range(2, 5):
                self.slots[n] = str(n) * 32
            self.sinks[0].stdout.feed_data(b"FX")
        else:
            self.sinks[0].stdout.feed_data(b"ZZ")

    def finish_checks(self):
        assert len(self.links) == len(self.sinks) and len(self.spaces) == 1
        assert len(self.sinks) in (1, 4) and set(self.slots) == {1, 2, 3, 4}
        assert self.requests == [(0, False)] + [(n, True) for n in range(2, len(self.sinks) + 1)]
        assert not self.ended and not any(s.count for s in self.sinks)


if __name__ == "__main__":
    run_probe(Controls, "terminal_controls_pair.mjs", __doc__)
