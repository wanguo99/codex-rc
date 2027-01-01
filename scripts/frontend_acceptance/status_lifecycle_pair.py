"""Check status lifecycle without changing the clock or operating on archived threads."""

from time import time

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget


class StatusLifeTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.first = None

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("archived"):
            if not params.get("currentAccountOnly"):
                self.unexpected.append("unscoped archive")
            return {"data": []}
        result = await super().rpc(ws, method, params)
        if method == "account/rateLimits/read":
            if self.first is None:
                self.first = int(time())
            result["rateLimits"]["primary"]["resetsAt"] = self.first + 198
        return result

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.account == "alpha" and all(frame.get("method") in READS for frame in self.frames)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        if mode == "python":
            assert any(p["archived"] for p in self.calls("thread/list"))
            limits = self.calls("account/rateLimits/read")
            assert len(limits) in (2, 3) and all(p == {} for p in limits)
        else:
            assert not self.calls("account/rateLimits/read")


if __name__ == "__main__":
    run_single(StatusLifeTarget, "status_lifecycle_pair.mjs", __doc__)
