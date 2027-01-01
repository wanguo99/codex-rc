"""A remembered active row, its saved position and explicit return to the phone list."""

from reading_pair import BookmarkTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(BookmarkTarget, "reopen_pair.mjs", __doc__)
