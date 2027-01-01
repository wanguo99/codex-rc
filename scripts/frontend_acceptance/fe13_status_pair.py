"""Check status priority after the first actionable control in an isolated Python target."""

from single_target import run_single
from status_scope_pair import ScopeTarget


if __name__ == "__main__":
    run_single(ScopeTarget, "fe13_status_pair.mjs", __doc__)
