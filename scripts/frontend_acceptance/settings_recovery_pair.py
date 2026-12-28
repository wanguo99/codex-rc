"""A denied synthetic profile, explicit retry, then one lost receipt and no automatic write."""

from rust_fixture import ACTIVE
from single_target import run_single
from status_controls_pair import StatusTarget

EXPECTED = {"threadId": ACTIVE, "permissions": "fixture-next"}


class RecoveryTarget(StatusTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/settings/update":
            if self.calls(method) != [EXPECTED] or len(self.calls("permissionProfile/list")) != 6:
                self.unexpected.append(method)
                return {}
            self.settings["activePermissionProfile"] = {"id": "fixture-next"}
            await self.emit("thread/settings/updated", threadSettings=self.settings)
            return {}
        result = await super().rpc(ws, method, params)
        # Calls 1–2 initialize the editor. The first server-side preflight
        # reads 3–4 and sees that the formerly allowed profile is now denied.
        if method == "permissionProfile/list" and len(self.calls(method)) == 4:
            result["data"][0]["allowed"] = False
        return result

    def verify(self, mode):
        self.check_scope(mode, [EXPECTED] if mode == "python" else [])
        assert self.running
        if mode == "python":
            assert len(self.calls("permissionProfile/list")) == 8
            assert self.settings["activePermissionProfile"] == {"id": "fixture-next"}


if __name__ == "__main__":
    run_single(RecoveryTarget, "settings_recovery_pair.mjs", __doc__)
