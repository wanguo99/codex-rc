"""Open in-chat search during a real isolated quota read. Use --narrow for the WebKit regression."""

from single_target import run_single
from transcript_pair import ReaderTarget


class FindTarget(ReaderTarget):
    preview = False


if __name__ == "__main__":
    run_single(FindTarget, "find_quota_pair.mjs", __doc__)
