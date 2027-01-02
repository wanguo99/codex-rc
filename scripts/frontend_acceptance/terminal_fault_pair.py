"""Controlled discovery failures on an existing synthetic PTY, with real Python error serialization."""

import asyncssh
from fastapi import HTTPException

from terminal_probe import BrowserTerminal, run_probe, terminal


class Fault(BrowserTerminal):
    kind = "persistent"
    phases = (
        "credentials",
        "capacity",
        "host",
        "restricted",
        "platform",
        "connection",
        "frame",
        "probe",
        "slot",
    )

    async def advance(self, step):
        self.require(len(self.steps) + 1 == len(self.links))
        self.require(len(self.sinks) == 2 and set(self.slots) == {1})

    async def discover(self, link, namespace):
        slots = await super().discover(link, namespace)
        if link in self.links[:2]:
            return slots
        self.require(link is self.links[-1] and len(self.steps) + 2 == len(self.links))
        step = self.steps[-1]
        # Request and response frames are unmodified. Exercise the server's error
        # translation at the inert dependency, never a real SSH failure or limit.
        if step == "credentials":
            raise asyncssh.PermissionDenied("fixture")
        if step == "capacity":
            raise HTTPException(429)
        if step == "host":
            raise asyncssh.HostKeyNotVerifiable("fixture")
        if step == "connection":
            raise OSError("fixture")
        if step == "frame":
            raise ValueError("fixture")
        if step == "slot":
            # Managed.select must refuse the retained instance after a different
            # instance occupies this slot, without calling start_pty.
            return {1: "a" * 32 if slots[1] != "a" * 32 else "b" * 32}
        raise terminal.Refused(step)

    def finish_checks(self):
        assert len(self.links) == len(self.phases) + 2 and len(self.spaces) == 1
        assert self.requests == [(0, False), (1, True)] and not self.ended
        assert set(self.slots) == {1}
        assert [(s.count, s.total) for s in self.sinks] == [(1, 1), (0, 0)]


if __name__ == "__main__":
    run_probe(Fault, "terminal_fault_pair.mjs", __doc__)
