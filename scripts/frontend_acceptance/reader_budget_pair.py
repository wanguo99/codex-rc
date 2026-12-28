"""Exhaust only the disposable Python app's in-memory read budget, without any load generator."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import patch

from plan_target import PlanTarget
from rust_fixture import ACTIVE
import runtime_pair_targets
from single_target import run_single


class SlotTarget(PlanTarget):
    def __init__(self, home):
        super().__init__(home)
        self.responses_seen = []
        self.running = False

    @asynccontextmanager
    async def listen(self):
        create = runtime_pair_targets.create_app

        def capture(config):
            app = create(config)
            budget = app.state.services.read_budget
            control = asyncio.Event()

            @app.middleware("http")
            async def occupy(request, call_next):
                if request.method == "GET" and request.url.path.endswith("/control"):
                    response = await call_next(request)
                    if response.status_code == 200:
                        control.set()
                    return response
                if request.method != "GET" or not request.url.path.endswith("/transcript"):
                    return await call_next(request)
                # Let the selection finish its independent control check first.
                await asyncio.wait_for(control.wait(), 10)
                reservations = []
                try:
                    if len(self.responses_seen) < 3:
                        free = budget.total_limit - sum(budget.targets.values())
                        # Caller, target, limits and endpoint remain unchanged.
                        # These counters never correspond to actual accounts or connections.
                        for i in range(free):
                            slot = (f"budget-owner-{i}", f"budget-target-{i}")
                            budget.acquire(*slot)
                            reservations.append(slot)
                    response = await call_next(request)
                    self.responses_seen.append((response.status_code, len(reservations)))
                    return response
                finally:
                    for slot in reservations:
                        budget.release(*slot)

            return app

        with patch.object(runtime_pair_targets, "create_app", capture):
            async with super().listen():
                yield self

    def verify(self, mode):
        self.verify_reads()
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        if mode == "python":
            assert [s for s, _ in self.responses_seen] == [429, 429, 429, 200]
            assert all(n > 0 for _, n in self.responses_seen[:3]) and not self.responses_seen[-1][1]
        else:
            assert not self.responses_seen
        assert any(p["threadId"] == ACTIVE for p in self.calls("thread/items/list"))


if __name__ == "__main__":
    run_single(SlotTarget, "reader_budget_pair.mjs", __doc__)
