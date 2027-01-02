"""Confirm that late prompt receipts do not retire a new edit on either device."""

from prompts_pair import PromptTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(PromptTarget, "fe13_prompt_pair.mjs", __doc__)
