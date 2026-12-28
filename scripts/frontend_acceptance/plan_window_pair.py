"""Floating plan and background events with an isolated read-only model catalog."""

from plan_modes_pair import ModeTarget
from rust_fixture import ACTIVE
from single_target import run_single


class WindowTarget(ModeTarget):
    sequence = ()

    async def rpc(self, ws, method, params):
        if method == "model/list":
            return {
                "data": [
                    {
                        "id": "fixture",
                        "model": "fixture",
                        "displayName": "Current",
                        "defaultReasoningEffort": "high",
                        "supportedReasoningEfforts": [{"reasoningEffort": "high"}],
                    }
                ]
            }
        if method == "permissionProfile/list":
            return {"data": [{"id": "fixture-profile", "allowed": True}]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        self.verify_reads({"model/list", "permissionProfile/list"})
        assert self.loaded == {ACTIVE} and not self.calls("thread/goal/get")
        assert len(self.calls("model/list")) == (1 if mode == "python" else 0)
        assert len(self.calls("permissionProfile/list")) == (1 if mode == "python" else 0)


if __name__ == "__main__":
    run_single(WindowTarget, "plan_window_pair.mjs", __doc__)
