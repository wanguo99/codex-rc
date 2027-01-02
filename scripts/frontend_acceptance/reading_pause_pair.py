"""Check a real opt-out while the other device is saving only its synthetic reading position."""

from reading_pair import BookmarkTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(BookmarkTarget, "reading_pause_pair.mjs", __doc__)
