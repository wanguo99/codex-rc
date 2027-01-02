"""Recheck bounded client-side frame validation over one authenticated synthetic subscription."""

from single_target import run_single
from transcript_pair import ReaderTarget


class StreamTarget(ReaderTarget):
    preview = False

    def verify(self, mode):
        super().verify(mode)
        assert not self.responses and not self.unexpected and self.pending is None


if __name__ == "__main__":
    run_single(StreamTarget, "stream_limits_pair.mjs", __doc__)
