"""Verify H099 through explicit cancellation without submitting a release or changing config."""

from codex_rc.plan_tool import CONFIG_READ_PARAMS
from plan_release_pair import Release
from single_target import run_single
from task_fixture_pair import READS, THREAD


class Inspect(Release):
    require_goals = True

    async def rpc(self, ws, method, params):
        assert method in READS or method == "config/read", "Unexpected operation during inspection"
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(backend, extra_reads={"config/read"})
        assert self.saved_checks >= 6 and not self.busy and not self.enabled and self.version == 0
        assert self.calls("thread/goal/get") == [THREAD] * 4
        assert self.calls("thread/queue/list") == [{**THREAD, "limit": 1}] * 2
        assert self.calls("config/read") == [CONFIG_READ_PARAMS] * 2
        assert (
            self.main is not None
            and len(self.readers) == 2
            and all(ws is not self.main for ws in self.readers)
        )
        assert not self.writers and not self.calls("thread/unsubscribe")
        assert len(self.calls("thread/resume")) == 1


if __name__ == "__main__":
    run_single(Inspect, "fe11_preflight_pair.mjs", __doc__)
