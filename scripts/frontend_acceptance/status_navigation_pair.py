"""Change the live selection while the first status dialog module is still loading."""

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget


class NavigationTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.loaded.add(SAVED)

    def meta(self, thread):
        data = super().meta(thread)
        if thread == SAVED:
            data.update(model="demo-next", effort="high", reasoningEffort="high")
        return data

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("archived") is True:
            return {"data": []}
        result = await super().rpc(ws, method, params)
        if method == "thread/resume" and params["threadId"] == SAVED:
            result.update(model="demo-next", effort="high", reasoningEffort="high")
        return result

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.account == "alpha" and all(frame.get("method") in READS for frame in self.frames)
        assert all(p["threadId"] in self.loaded for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        assert any(p["archived"] for p in self.calls("thread/list")) == (mode == "python")
        if mode == "python":
            assert self.calls("account/rateLimits/read") in ([{}], [{}, {}])
            assert len(self.calls("model/list")) in (2, 4)
            assert len(self.calls("permissionProfile/list")) == 4
        else:
            assert not any(
                self.calls(key) for key in ("model/list", "permissionProfile/list", "account/rateLimits/read")
            )


if __name__ == "__main__":
    run_single(NavigationTarget, "status_navigation_pair.mjs", __doc__)
