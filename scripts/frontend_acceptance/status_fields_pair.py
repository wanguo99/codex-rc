"""Persist status fields through the test account only, with expiring fixture windows."""

from time import time

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget


class StatusFieldsTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.reset = None

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "account/rateLimits/read":
            if self.reset is None:
                self.reset = int(time())
            for key in ("primary", "secondary"):
                result["rateLimits"][key]["resetsAt"] = self.reset
        return result

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and not self.steps
        assert self.pending is None and self.account == "alpha"
        assert all(frame.get("method") in READS for frame in self.frames)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        limits = self.calls("account/rateLimits/read")
        assert bool(limits) == (mode == "python") and all(p == {} for p in limits)
        assert not self.calls("model/list") and not self.calls("permissionProfile/list")


if __name__ == "__main__":
    run_single(StatusFieldsTarget, "status_fields_pair.mjs", __doc__)
