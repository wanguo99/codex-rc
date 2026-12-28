"""Observe a failed pending index while the same target's catalog is still in flight."""

from interaction_index_pair import IndexTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(lambda home: IndexTarget(home, "errors"), "interaction_index_lag_pair.mjs", __doc__)
