"""Validate a threadless plan-tool receipt against an in-memory configuration only."""

from plan_settings_pair import Config
from single_target import run_single


class Plan(Config):
    async def rpc(self, ws, method, params):
        value = await super().rpc(ws, method, params)
        # The synthetic flag changed in memory; the protocol status is uncertain.
        return {"status": "unverified"} if method == "config/value/write" else value

    def verify(self, mode):
        self.verify_config(mode, [(0, True)])
        if mode == "python":
            assert self.enabled is True and self.version == 1
            assert len(self.writers) == 1 and len(self.readers) == 3


if __name__ == "__main__":
    run_single(Plan, "receipt_plan_tool_pair.mjs", __doc__)
