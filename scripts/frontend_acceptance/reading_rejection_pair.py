"""A reader competes with a second device, then a third toggles sync for the synthetic account."""

from reading_pair import BookmarkTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(BookmarkTarget, "reading_rejection_pair.mjs", __doc__)
