"""Delay and fail local dialog assets, cancel real catalog reads. No native or settings writes."""

from single_target import run_single
from status_controls_pair import StatusTarget

if __name__ == "__main__":
    run_single(StatusTarget, "status_loading_pair.mjs", __doc__)
