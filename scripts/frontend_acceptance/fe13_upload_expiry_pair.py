"""Exercise actual 401 responses on both sides of the file destination check."""

from task_fixture_pair import run_cases
from upload_receipt_pair import ProjectReceipt

if __name__ == "__main__":
    # ProjectReceipt verifies an empty SFTP tree and no message or turn.
    run_cases(ProjectReceipt, "fe13_upload_expiry_pair.mjs", __doc__, ("control", "transfer"))
