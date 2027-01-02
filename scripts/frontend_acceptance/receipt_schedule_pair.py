"""Follow a single original, unknown message receipt on a synthetic account.

Repeat with --case serial|visibility|retry|expired|denied|rate|overflow.
Only H068 is exercised. No batch call is issued or inferred.
"""

from receipt_history_pair import UnknownReceipt
from task_fixture_pair import run_cases

CASES = ("serial", "visibility", "retry", "expired", "denied", "rate", "overflow")

if __name__ == "__main__":
    run_cases(lambda home, _: UnknownReceipt(home), "receipt_schedule_pair.mjs", __doc__, CASES)
