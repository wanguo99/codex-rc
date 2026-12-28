"""Clipboard-only resume metadata on the fixed synthetic Linux target. Never execute commands."""

from single_target import run_single
from transcript_pair import ReaderTarget


class CopyTarget(ReaderTarget):
    preview = False


if __name__ == "__main__":
    run_single(CopyTarget, "resume_copy_pair.mjs", __doc__)
