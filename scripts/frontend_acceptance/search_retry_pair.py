"""Drop one browser delivery of the real read-only history POST."""

from single_target import run_single
from transcript_pair import ReaderTarget


class SearchTarget(ReaderTarget):
    preview = False


if __name__ == "__main__":
    run_single(SearchTarget, "search_retry_pair.mjs", __doc__)
