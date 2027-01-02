"""Keep a real control snapshot while the browser temporarily loses both catalog reads."""

from contextlib import asynccontextmanager
import logging

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget


class UnavailableTarget(StatusTarget):
    @asynccontextmanager
    async def listen(self):
        # Capture only the expected malformed-page diagnostic. No request ID
        # leaves this disposable process. Unexpected failures still propagate.
        self.rejected = 0
        log = logging.getLogger("codex_rc.server.budget")

        def observe(record):
            args = record.args
            if (
                record.msg.startswith("Workspace read failed ")
                and isinstance(args, tuple)
                and len(args) == 6
                and args[:2] == ("threads", 503)
                and args[-1] == "invalid_response"
            ):
                self.rejected += 1
                return False
            return True

        log.addFilter(observe)
        try:
            async with super().listen():
                yield self
        finally:
            log.removeFilter(observe)

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("searchTerm") == "alpha":
            return {"data": None}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.account == "alpha" and all(frame.get("method") in READS for frame in self.frames)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        assert not self.calls("model/list") and not self.calls("permissionProfile/list")
        assert self.calls("account/rateLimits/read") == ([{}] if mode == "python" else [])
        assert not self.steps
        assert self.rejected == (1 if mode == "python" else 0)
        assert any(p.get("searchTerm") == "alpha" for p in self.calls("thread/list"))


if __name__ == "__main__":
    run_single(UnavailableTarget, "status_unavailable_pair.mjs", __doc__)
