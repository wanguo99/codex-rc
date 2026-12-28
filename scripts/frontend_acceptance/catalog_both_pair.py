"""Two independent, repeated native cursors. No model or permission writes."""

from single_target import run_single
from status_controls_pair import StatusTarget


class Both(StatusTarget):
    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method in ("model/list", "permissionProfile/list") and params.get("cursor"):
            result["nextCursor"] = params["cursor"]
        return result

    def verify(self, mode):
        self.check_scope(mode)
        if mode == "python":
            assert all(len(self.calls(key)) == 2 for key in ("model/list", "permissionProfile/list"))


if __name__ == "__main__":
    run_single(Both, "catalog_both_pair.mjs", __doc__)
