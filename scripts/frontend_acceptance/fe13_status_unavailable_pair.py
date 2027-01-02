"""Check status after a real target-specific 503 reaches the selected session."""

from single_target import run_single
from status_unavailable_pair import UnavailableTarget

if __name__ == "__main__":
    run_single(UnavailableTarget, "fe13_status_unavailable_pair.mjs", __doc__)
