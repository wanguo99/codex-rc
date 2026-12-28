"""Withhold bookmark receipts, then verify only fresh reads and the latest placement are sent."""

from reading_pair import BookmarkTarget
from single_target import run_single

if __name__ == "__main__":
    run_single(BookmarkTarget, "reading_resume_pair.mjs", __doc__)
