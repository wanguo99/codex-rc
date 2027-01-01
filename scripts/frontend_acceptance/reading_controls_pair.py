"""Check which bubbled clicks can dismiss a pending synthetic question or change reading layout."""

from rust_fixture import question
from single_target import run_single
from transcript_pair import ReaderTarget


class QuestionTarget(ReaderTarget):
    preview = False

    def __init__(self, home):
        super().__init__(home)
        self.pending = question()

    def verify(self, mode):
        super().verify(mode)
        assert self.pending == question()
        assert not self.responses


if __name__ == "__main__":
    run_single(QuestionTarget, "reading_controls_pair.mjs", __doc__)
