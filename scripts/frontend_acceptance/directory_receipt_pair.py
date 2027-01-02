"""Allow one synthetic session creation. Check the read retry and lost reply separately."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class ReceiptTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.created = None

    def meta(self, thread):
        row = super().meta(thread)
        if self.created == thread:
            row.update(cwd="/workspace", name="Fixture receipt")
        return row

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "thread/start":
            self.created = result["thread"]["id"]
            return {"thread": self.meta(self.created)}
        return result

    def verify(self, _mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.created and self.loaded == {ACTIVE, self.created}
        assert self.saved == {ACTIVE, SAVED, self.created}
        assert all(p["threadId"] in self.loaded for p in self.calls("thread/resume"))
        assert self.calls("thread/start") == [{"cwd": "/workspace"}]
        assert [p["path"] for p in self.calls("fs/getMetadata")] == ["/workspace"]
        assert not any(frame.get("method", "").startswith("turn/") for frame in self.frames)
        assert {p.name for p in (self.file_root / "workspace").iterdir()} == {"example"}


if __name__ == "__main__":
    run_single(ReceiptTarget, "directory_receipt_pair.mjs", __doc__)
