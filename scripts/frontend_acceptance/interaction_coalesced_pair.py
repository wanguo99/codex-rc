"""Delay empty index reads across a synthetic async question edit. Never send a native response."""

from interaction_dismissal_pair import DismissalTarget
from single_target import run_single

if __name__ == "__main__":
    run_single(DismissalTarget, "interaction_coalesced_pair.mjs", __doc__)
