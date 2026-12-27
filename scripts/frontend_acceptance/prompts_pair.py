"""Check a single prompt library from two isolated devices without sending a message."""

from single_target import run_single
from transcript_pair import ReaderTarget


class PromptTarget(ReaderTarget):
    preview = False


if __name__ == "__main__":
    run_single(PromptTarget, "prompts_pair.mjs", __doc__)
