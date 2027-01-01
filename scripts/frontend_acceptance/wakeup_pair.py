"""Probe foreground events and reconnection on one synthetic reader, both browser widths.

Use the runtime_pair.py invocation. No commands, terminals or user targets.
"""

from single_target import run_single
from transcript_pair import ReaderTarget


class WakeupTarget(ReaderTarget):
    preview = False

    def verify(self, mode):
        super().verify(mode)
        assert not self.responses
        for frame in self.frames:
            method = frame.get("method", "")
            assert not method.startswith(("turn/", "command/", "terminal/"))
            assert method not in {"thread/settings/update", "thread/compact/start"}


if __name__ == "__main__":
    run_single(WakeupTarget, "wakeup_pair.mjs", __doc__)
