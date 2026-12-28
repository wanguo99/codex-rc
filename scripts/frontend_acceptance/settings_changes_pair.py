"""Only allow an exact sequence of next-turn settings on a synthetic target."""

from rust_fixture import ACTIVE
from single_target import run_single
from status_controls_pair import StatusTarget

WRITES = [
    {"threadId": ACTIVE, "model": "demo-next", "effort": "high"},
    {"threadId": ACTIVE, "model": "demo", "effort": "low", "serviceTier": "fixture-fast"},
    {"threadId": ACTIVE, "permissions": "fixture-next"},
    {"threadId": ACTIVE, "permissions": "fixture-other"},
    {"threadId": ACTIVE, "model": "demo-next", "effort": "medium"},
    {"threadId": ACTIVE, "model": "demo", "effort": "low", "serviceTier": None},
    {"threadId": ACTIVE, "model": "demo", "effort": "medium"},
]


class ChangesTarget(StatusTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/settings/update":
            received = self.calls(method)
            if received != WRITES[: len(received)]:
                self.unexpected.append(method)
                return {}
            if "permissions" in params:
                self.settings["activePermissionProfile"] = {"id": params["permissions"]}
            else:
                self.settings.update({k: v for k, v in params.items() if k != "threadId"})
            await self.emit("thread/settings/updated", threadSettings=self.settings)
            return {}
        result = await super().rpc(ws, method, params)
        if method == "model/list" and not params.get("cursor"):
            result["data"][0]["serviceTiers"] = [{"id": "fixture-fast", "name": "fAsT"}]
        return result

    def verify(self, mode):
        self.check_scope(mode, WRITES if mode == "python" else [])
        assert self.running and not self.unexpected
        if mode == "python":
            assert self.settings == {
                "modelProvider": "fixture",
                "model": "demo",
                "effort": "medium",
                "serviceTier": None,
                "activePermissionProfile": {"id": "fixture-other"},
            }


if __name__ == "__main__":
    run_single(ChangesTarget, "settings_changes_pair.mjs", __doc__)
