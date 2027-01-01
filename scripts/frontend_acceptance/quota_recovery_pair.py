"""Use an idle synthetic quota failure. Recovery must never resend a message."""

from time import monotonic

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import READS, StatusTarget


class RecoveryTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.timestamps = []

    def meta(self, thread):
        meta = super().meta(thread)
        if thread == ACTIVE:
            meta["status"] = {"type": "systemError"}
        return meta

    async def rpc(self, ws, method, params):
        if method == "account/rateLimits/read":
            self.timestamps.append(monotonic())
            used = {"primary": {"usedPercent": 100, "windowDurationMins": 300}}
            clear = {"primary": {"usedPercent": 15, "windowDurationMins": 300}}
            # Only a single unambiguous group or the explicit codex group is usable.
            groups = [{"single": used}, {"first": clear, "second": clear}, {"other": used, "codex": clear}]
            return {"rateLimitsByLimitId": groups[min(len(self.timestamps) - 1, 2)]}
        result = await super().rpc(ws, method, params)
        if method == "thread/turns/list" and params["threadId"] == ACTIVE:
            result["data"][0].update(
                status="failed",
                error={"codexErrorInfo": "usageLimitExceeded", "message": "Synthetic quota failure"},
            )
        return result

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert not self.running and self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and not self.steps
        assert self.pending is None and self.account == "alpha"
        assert all(frame.get("method") in READS for frame in self.frames)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        assert self.calls("account/rateLimits/read") == [{}] * (3 if mode == "python" else 0)
        assert all(b - a >= 15 for a, b in zip(self.timestamps, self.timestamps[1:], strict=False))


if __name__ == "__main__":
    run_single(RecoveryTarget, "quota_recovery_pair.mjs", __doc__)
