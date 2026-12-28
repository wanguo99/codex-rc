"""Synthetic composition events on a narrow browser. No OS keyboard or clipboard."""

from terminal_probe import BrowserTerminal, run_probe


class Candidate(BrowserTerminal):
    def finish_checks(self):
        assert len(self.links) == len(self.sinks) == len(self.spaces) == 1
        assert self.requests == [(0, False)] and not self.ended and not self.slots
        assert self.sinks[0].count == 4 and self.sinks[0].total == 10


if __name__ == "__main__":
    run_probe(Candidate, "terminal_candidate_pair.mjs", __doc__)
