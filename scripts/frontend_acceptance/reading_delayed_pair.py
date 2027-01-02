"""Release genuine scoped preferences after first paint on two independent devices."""

from reading_pair import BookmarkTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(BookmarkTarget, "reading_delayed_pair.mjs", __doc__)
