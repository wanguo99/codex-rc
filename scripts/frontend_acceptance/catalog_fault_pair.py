"""Verify independent catalog failures using only synthetic read-only RPC pages."""

from single_target import run_single
from status_controls_pair import StatusTarget


class CatalogTarget(StatusTarget):
    def __init__(self, home):
        super().__init__(home)
        self.settings["model"] = "retired"

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "model/list" and params.get("cursor"):
            result["data"][-1].pop("displayName")
            if len(self.calls(method)) == 2:
                # Only the first model catalog repeats its own cursor.
                result["nextCursor"] = params["cursor"]
        if method == "permissionProfile/list" and params.get("cursor") and len(self.calls(method)) == 4:
            # The next open recovers models but loses the permission catalog.
            result["nextCursor"] = params["cursor"]
        return result

    def verify(self, mode):
        self.check_scope(mode)
        if mode == "python":
            # Healthy models are cached. A failed catalog must not be cached.
            assert len(self.calls("model/list")) == 4
            assert len(self.calls("permissionProfile/list")) == 6


if __name__ == "__main__":
    run_single(CatalogTarget, "catalog_fault_pair.mjs", __doc__)
