"""Return a more restrictive policy for the only disposable registry entry."""

from contextlib import asynccontextmanager
from unittest.mock import patch
from codex_rc.server.registry import TargetRegistry
from terminal_probe import BrowserTerminal, run_probe


class ControlOnly(BrowserTerminal):
    @asynccontextmanager
    async def listen(self):
        with patch.object(TargetRegistry, "terminal_restricted", return_value=True) as policy:
            self.policy = policy
            async with super().listen():
                yield self

    async def connect(self, binding, credential):
        self.require(False)

    def finish_checks(self):
        assert self.policy.called and not self.links and not self.sinks
        assert not self.requests and not self.slots and not self.ended and not self.spaces


if __name__ == "__main__":
    run_probe(ControlOnly, "terminal_control_only_pair.mjs", __doc__)
