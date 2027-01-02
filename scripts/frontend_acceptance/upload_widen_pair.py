"""Pass --narrow. Retain the approved synthetic upload across layout changes."""

from delivery_pair import Delivery
from single_target import run_single


class WidenUpload(Delivery):
    def verify(self, mode):
        self.verify_delivery([], running=False)
        workspace = self.file_root / "workspace"
        assert set(self.file_root.iterdir()) == {workspace}
        assert not any((workspace / "example").iterdir())
        expected = {"example"}
        if mode == "python":
            expected.add("fixture.txt")
            path = workspace / "fixture.txt"
            assert path.is_file() and not path.is_symlink() and path.read_bytes() == b"a" * 9
        assert {p.name for p in workspace.iterdir()} == expected


if __name__ == "__main__":
    run_single(WidenUpload, "upload_widen_pair.mjs", __doc__)
