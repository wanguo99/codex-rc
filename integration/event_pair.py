"""Observe only bounded protocol facts on the real two-device approval scenario."""

from interaction_pair import InteractionTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(InteractionTarget, "event_pair.mjs", __doc__)
