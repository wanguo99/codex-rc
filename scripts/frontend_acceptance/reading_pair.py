"""Check reading position persistence and restoration on distinct synthetic devices."""

from single_target import run_single
from transcript_pair import ReaderTarget


class BookmarkTarget(ReaderTarget):
    preview = False

    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.text = "\n\n".join(f"Reading fixture paragraph {i}" for i in range(120))


if __name__ == "__main__":
    run_single(BookmarkTarget, "reading_pair.mjs", __doc__)
