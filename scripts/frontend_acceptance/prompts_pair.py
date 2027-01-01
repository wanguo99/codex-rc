"""Check a single prompt library from two isolated devices without sending a message."""

from single_target import run_single
from transcript_pair import ReaderTarget


class PromptTarget(ReaderTarget):
    preview = False
    # INT-007: both current services may read a four-item page for the catalog clock.
    require_item_clock = True


if __name__ == "__main__":
    run_single(PromptTarget, "prompts_pair.mjs", __doc__)
