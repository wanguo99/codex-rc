"""FE6.2. Reconnect an isolated target twice, changing its synthetic native account once."""

from uuid import uuid4

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class DraftTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False
        self.other = str(uuid4())
        self.loaded.add(self.other)
        self.saved.add(self.other)

    def meta(self, thread):
        row = super().meta(thread)
        if thread == self.other:
            row.update(name="alpha second")
        return row

    async def rpc(self, ws, method, params):
        if method == "account/read" and len(self.auth) >= 3:
            self.account = "beta"
        return await super().rpc(ws, method, params)

    def verify(self, _mode):
        assert len(self.auth) == 3 and set(self.paths) == {self.expected_path}
        assert self.account == "beta"
        assert self.loaded == {ACTIVE, self.other}
        assert self.saved == {ACTIVE, SAVED, self.other}
        assert not self.unexpected and not self.responses
        assert not self.calls("thread/start")
        assert all(p["threadId"] in self.loaded for p in self.calls("thread/resume"))
        assert not any(x.get("method", "").startswith("turn/") for x in self.frames)
        assert {p.name for p in self.file_root.iterdir()} == {"workspace"}
        work = self.file_root / "workspace"
        assert {p.name for p in work.iterdir()} == {"example"}
        assert not any((work / "example").iterdir())


if __name__ == "__main__":
    run_single(DraftTarget, "draft_pair.mjs", __doc__)
