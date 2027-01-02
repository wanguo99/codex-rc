"""Protect a read-only pending card when H091 reports an access error.

Run --case dock-expired|dock-forbidden|dock-missing|inline-expired|inline-forbidden|inline-missing.
Only the expired variant removes the temporary browser's own synthetic cookie.
"""

from interaction_reads_pair import ReadOnlyPending
from task_fixture_pair import run_cases

CASES = tuple(
    f"{view}-{reason}" for view in ("dock", "inline") for reason in ("expired", "forbidden", "missing")
)

if __name__ == "__main__":
    run_cases(lambda home, _: ReadOnlyPending(home), "interaction_access_pair.mjs", __doc__, CASES)
