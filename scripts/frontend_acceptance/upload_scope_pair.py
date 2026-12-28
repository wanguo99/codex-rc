"""Check project upload progress and late replies in an isolated SFTP jail.

stale holds a completed reply until this browser actually logs out.
detail observes a rejected upload to an existing path, including controlled
error envelope variants. No case submits a message or overwrites a file.
"""

from delivery_pair import Delivery
from task_fixture_pair import run_cases


class UploadScope(Delivery):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        self.workspace = self.file_root / "workspace"
        if self.case == "detail":
            (self.workspace / "existing.bin").write_bytes(b"original")

    def verify(self, mode):
        self.verify_delivery([], running=False)
        files = {}
        if self.case == "detail":
            files["existing.bin"] = b"original"
        elif mode == "python":
            files["reply.bin"] = b"12345678"
        assert set(self.file_root.iterdir()) == {self.workspace}
        assert not any((self.workspace / "example").iterdir())
        assert {p.name for p in self.workspace.iterdir()} == {"example", *files}
        for name, data in files.items():
            path = self.workspace / name
            assert path.is_file() and not path.is_symlink() and path.read_bytes() == data


if __name__ == "__main__":
    run_cases(UploadScope, "upload_scope_pair.mjs", __doc__, ("stale", "detail"))
