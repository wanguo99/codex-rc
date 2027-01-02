"""Consent and stale-result checks. The terminal can only count bytes, never start a process."""

from rust_fixture import ACTIVE
from terminal_probe import BrowserTerminal, run_probe


class Resume(BrowserTerminal):
    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.slots and not self.ended
        sink = self.sinks[0]
        # One newer keystroke, then two desktop or three touch confirmations.
        size = len("codex resume --remote unix://") + len(self.expected_path) + 1 + len(ACTIVE) + 1
        assert sink.count in (3, 4)
        assert sink.total == (sink.count - 1) * size + 1


if __name__ == "__main__":
    run_probe(Resume, "terminal_resume_pair.mjs", __doc__)
