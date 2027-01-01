"""Check the displayed catalogue survives a controlled non-expiry directory conflict."""

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from transcript_pair import ReaderTarget


class FaultTarget(ReaderTarget):
    def verify(self, _mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert self.calls("thread/list")
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        for frame in self.frames:
            method = frame.get("method", "")
            assert not method.startswith("turn/")
            assert method not in {"thread/start", "thread/delete", "thread/archive", "thread/name/set"}


if __name__ == "__main__":
    run_single(FaultTarget, "directory_refresh_pair.mjs", __doc__)
