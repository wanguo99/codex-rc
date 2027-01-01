"""Deliver a disabled revision read around a second device's explicit opt-in."""

from reading_pair import BookmarkTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(BookmarkTarget, "reading_disabled_get_pair.mjs", __doc__)
