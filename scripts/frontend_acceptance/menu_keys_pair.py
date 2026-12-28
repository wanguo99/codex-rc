"""Pair keyboard edits and appearance read races against one disposable workspace."""

from reading_pair import BookmarkTarget
from single_target import run_single

if __name__ == "__main__":
    run_single(BookmarkTarget, "menu_keys_pair.mjs", __doc__)
