"""Observe two real read-only refresh intervals and lose one read in the browser."""

import asyncio
from time import time

from planning_pair import PlanningTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from status_controls_pair import BRANCH, READS


class RefreshTarget(PlanningTarget):
    def meta(self, thread):
        name = ("alpha current", "alpha changed", "alpha restored")[len(self.steps)]
        return {
            **super().meta(thread),
            "name": name if thread == ACTIVE else "alpha history",
            "gitInfo": {"branch": BRANCH},
        }

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if len(self.steps) >= 2 or line != b"tick\n":
                self.unexpected.append("stage")
                return
            # A read-side catalog update for the same active thread, no command.
            self.steps.append(line)
            await self.emit("thread/name/updated", threadName=self.meta(ACTIVE)["name"])
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def rpc(self, ws, method, params):
        if method == "account/rateLimits/read":
            now = int(time())
            if len(self.calls(method)) > 1:
                return {
                    "rateLimits": {
                        "limitId": "new",
                        "limitName": "恢复后的额度",
                        "primary": {"usedPercent": 45, "windowDurationMins": 45, "resetsAt": now + 420},
                        "secondary": {"usedPercent": 70},
                    }
                }
            return {
                "rateLimitsByLimitId": {
                    "codex": {
                        "limitName": "初始额度",
                        "primary": {"usedPercent": 27, "windowDurationMins": 300, "resetsAt": now + 11865},
                        "secondary": {
                            "usedPercent": 64,
                            "windowDurationMins": 10080,
                            "resetsAt": now + 401 * 86400 + 27000,
                        },
                    },
                    "extra": {
                        "limitName": "补充额度",
                        "primary": {"usedPercent": 31, "windowDurationMins": 85},
                        "secondary": {"usedPercent": 75},
                    },
                }
            }
        if method not in READS:
            self.unexpected.append(method)
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert not self.responses and not self.unexpected and self.pending is None
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(frame.get("method") in READS for frame in self.frames)
        assert not self.calls("permissionProfile/list") and not self.calls("model/list")
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        count = 2 if mode == "python" else 0
        assert self.steps == [b"tick\n"] * count
        assert self.calls("account/rateLimits/read") == [{}] * count


if __name__ == "__main__":
    run_single(RefreshTarget, "quota_refresh_pair.mjs", __doc__)
