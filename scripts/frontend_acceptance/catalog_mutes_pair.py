"""Appearance revision coalescing on two disposable browsers with one synthetic account."""

from preference_races_pair import RaceTarget
from single_target import run_single

if __name__ == "__main__":
    run_single(RaceTarget, "catalog_mutes_pair.mjs", __doc__)
