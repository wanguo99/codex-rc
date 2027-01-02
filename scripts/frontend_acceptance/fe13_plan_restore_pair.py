"""Check the current history-only plan contract on an isolated native release and reattachment."""

from plan_restore_pair import RestoreTarget
from single_target import run_single

if __name__ == "__main__":
    run_single(RestoreTarget, "fe13_plan_restore_pair.mjs", __doc__)
