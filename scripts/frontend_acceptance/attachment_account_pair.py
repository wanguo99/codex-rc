"""Exercise a controlled native-account scope transition on a real preference read.

Only the browser delivery of the scope is changed. The separate target and
authenticated owner remain unchanged. Use --case inline or --case upload.
"""

from delivery_pair import Delivery
from task_fixture_pair import run_cases


class Scope(Delivery):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case

    def verify(self, mode):
        self.verify_delivery([], running=False)
        root = self.file_root / "workspace"
        expected = {"example"}
        if self.case == "upload" and mode == "python":
            expected.add("initial.bin")
            path = root / "initial.bin"
            assert path.is_file() and not path.is_symlink() and path.read_bytes() == b"12345678"
        assert set(self.file_root.iterdir()) == {root}
        assert not any((root / "example").iterdir())
        assert {p.name for p in root.iterdir()} == expected


if __name__ == "__main__":
    run_cases(Scope, "attachment_account_pair.mjs", __doc__, ("inline", "upload"))
