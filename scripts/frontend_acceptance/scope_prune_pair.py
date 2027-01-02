"""Retire preference and quota responses on a real target-version removal."""

from epoch_locator_pair import run_reader
from version_shift_pair import Changed


class Pruned(Changed):
    expected = ("offline", "online")

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "account/rateLimits/read" and self.steps:
            result["rateLimits"]["primary"]["usedPercent"] = 35
        return result

    def verify(self, mode):
        super().verify(mode)
        assert self.calls("account/rateLimits/read") == ([{}, {}] if mode == "python" else [])


if __name__ == "__main__":
    run_reader(Pruned, "scope_prune_pair.mjs")
