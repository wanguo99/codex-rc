"""Read a cold pin and modify only per-account preferences in a synthetic catalog."""

from catalog_pair import CatalogTarget, LAST
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class RankedTarget(CatalogTarget):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False

    def verify(self, mode):
        self.verify_reads()
        assert self.saved == {ACTIVE, SAVED, LAST} and self.loaded == {ACTIVE}
        calls = self.calls("thread/list")
        assert all(p["currentAccountOnly"] and not p["archived"] for p in calls)
        assert not {j.get("method") for j in self.frames} - {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
            "thread/unsubscribe",
        }
        if mode == "python":
            checks = [p for p in calls if p.get("includedThreadIds") == [LAST] and p["limit"] == 100]
            assert checks and all(p["useStateDbOnly"] for p in checks)
            assert any(
                set(p.get("includedThreadIds", [])) == {ACTIVE, SAVED, LAST} and p["limit"] == 100
                for p in calls
            )
            assert any(
                set(p.get("includedThreadIds", [])) == {SAVED, LAST} and p["limit"] == 100 for p in calls
            )


if __name__ == "__main__":
    run_single(RankedTarget, "ranked_batch_pair.mjs", __doc__)
