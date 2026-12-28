"""Check an ambiguous plan release and manual review on a synthetic, idle thread."""

from plan_settings_pair import Config
from single_target import run_single
from task_fixture_pair import THREAD


class Pending(Config):
    def meta(self, thread):
        return {**super().meta(thread), "path": "/synthetic/session"}

    async def rpc(self, ws, method, params):
        if method == "thread/unsubscribe":
            return {"status": "unverified"}
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_config(backend, extra=[("thread/unsubscribe", THREAD)])
        assert not self.writers


if __name__ == "__main__":
    run_single(Pending, "plan_review_pair.mjs", __doc__)
