"""Disposable Linux directory selection, SFTP creation and native session checks."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class DirectoryTarget(Target):
    """Use the fixture's private SFTP root and a synthetic native account."""

    def __init__(self, home):
        super().__init__(home, "alpha")
        self.created = {}

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.created:
            row.update(cwd=self.created[thread], name="Created in session-dir")
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/start":
            assert params == {"cwd": "/workspace/session-dir"}
            assert not self.created
            assert (self.file_root / "workspace/session-dir").is_dir()
            result = await super().rpc(ws, method, params)
            thread = result["thread"]["id"]
            self.created[thread] = params["cwd"]
            return {"thread": self.meta(thread)}
        return await super().rpc(ws, method, params)

    def verify(self, _mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert len(self.created) == 1
        assert self.loaded == {ACTIVE, *self.created}
        assert self.saved == {ACTIVE, SAVED, *self.created}
        assert all(p["threadId"] in self.loaded for p in self.calls("thread/resume"))
        calls = [
            frame["method"]
            for frame in self.frames
            if frame.get("method") in ("fs/getMetadata", "thread/start")
        ]
        assert calls == ["fs/getMetadata", "thread/start"], calls
        assert [call["path"] for call in self.calls("fs/getMetadata")] == ["/workspace/session-dir"]
        assert not any(frame.get("method", "").startswith("turn/") for frame in self.frames)
        assert {p.name for p in (self.file_root / "workspace").iterdir()} == {"session-dir", "example"}


if __name__ == "__main__":
    run_single(DirectoryTarget, "directory_pair.mjs", __doc__)
