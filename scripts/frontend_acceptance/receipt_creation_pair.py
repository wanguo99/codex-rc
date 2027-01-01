"""A signed synthetic working directory, a previous row and one new session."""

from directory_receipt_pair import ReceiptTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import READS


class CreationHistory(ReceiptTarget):
    async def rpc(self, ws, method, params):
        if method == "model/list":
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.created and self.created not in (ACTIVE, SAVED)
        assert self.saved == self.loaded == {ACTIVE, SAVED, self.created}
        assert self.calls("thread/start") == [{"cwd": "/workspace"}]
        assert [p["path"] for p in self.calls("fs/getMetadata")] == ["/workspace"]
        resumes = [p["threadId"] for p in self.calls("thread/resume")]
        assert resumes.count(SAVED) == 1 and set(resumes) <= self.saved
        allowed = READS | {"thread/start", "fs/getMetadata", "model/list"}
        assert all(frame.get("method") in allowed for frame in self.frames)
        assert {p.name for p in (self.file_root / "workspace").iterdir()} == {"example"}


if __name__ == "__main__":
    run_single(CreationHistory, "receipt_creation_pair.mjs", __doc__)
