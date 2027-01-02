"""Unmount the disposable page's actual Vue app and check the bookmark on a second device."""

from reading_pair import BookmarkTarget
from single_target import run_single

if __name__ == "__main__":
    run_single(BookmarkTarget, "reading_unmount_pair.mjs", __doc__)
