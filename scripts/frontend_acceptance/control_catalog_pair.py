"""Check H045, H067 and H086 on new catalog revisions without issuing a resume."""

from reader_poll_pair import PollTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(PollTarget, "control_catalog_pair.mjs", __doc__)
