"""Two devices edit the same synthetic account's session menus."""

from reading_pair import BookmarkTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(BookmarkTarget, "menu_revision_pair.mjs", __doc__)
