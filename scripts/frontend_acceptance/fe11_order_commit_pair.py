"""Exercise H114 on a supported build. The original unsupported-backend probe is unchanged."""

from fe11_preferences_pair import ListsOnly
from single_target import run_single


if __name__ == "__main__":
    run_single(ListsOnly, "fe11_order_commit_pair.mjs", __doc__)
