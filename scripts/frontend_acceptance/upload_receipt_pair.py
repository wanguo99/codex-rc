"""One ephemeral SSH/SFTP root and a single synthetic loaded thread.

--case button|enter pauses one real upload reply while a synthetic message
is sent. malformed checks only browser handling after genuine SFTP success.
expired removes only this test's browser cookie before the upload.
limits inspects the real deployment response then supplies tighter UI limits.
"""

from delivery_pair import FIRST, Delivery
from task_fixture_pair import run_cases

CASES = ("button", "enter", "malformed", "expired", "limits")
BODY = b"fixture bytes"


class ProjectReceipt(Delivery):
    def __init__(self, home, case):
        super().__init__(home)
        self.case = case

    def verify(self, mode):
        sending = self.case in ("button", "enter")
        self.verify_delivery([("turn/start", FIRST)] if sending else [], running=sending)
        files = set()
        if mode == "python":
            if sending:
                files = {"single.bin"}
            elif self.case == "malformed":
                files = {"name.bin", "size.bin", "empty.bin", "status.bin"}
        workspace = self.file_root / "workspace"
        assert set(self.file_root.iterdir()) == {workspace}
        assert not any((workspace / "example").iterdir())
        assert {p.name for p in workspace.iterdir()} == {"example", *files}
        for name in files:
            path = workspace / name
            assert path.is_file() and not path.is_symlink() and path.read_bytes() == BODY


if __name__ == "__main__":
    run_cases(ProjectReceipt, "upload_receipt_pair.mjs", __doc__, CASES)
