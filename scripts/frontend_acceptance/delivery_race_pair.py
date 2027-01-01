"""Two separate browser devices submit from the same synthetic idle state."""

import asyncio
from unittest.mock import patch

from codex_rc.server.web import create_app
from delivery_pair import Delivery, FIRST
from single_target import run_single

PEER = "paired peer"


class Concurrent(Delivery):
    lanes = None
    overlap = False

    async def reply(self, ws, method, params):
        if method == "turn/start" and self.lanes is not None:
            # Only the synthetic App Server is paused. Inspect the real Python lane
            # before emitting any activity or acknowledging the first turn.
            async with asyncio.timeout(6):
                while not any(lane.count == 2 and lane.lock.locked() for lane in self.lanes.values()):
                    await asyncio.sleep(0.01)
            self.overlap = len(self.lanes) == 1
        return await super().reply(ws, method, params)

    def verify(self, mode):
        starts = self.calls("turn/start")
        assert len(starts) == 1
        first = starts[0]["input"][0]["text"]
        assert first in (FIRST, PEER)
        expected = [("turn/start", first)]
        if mode == "python":
            assert self.overlap and self.lanes == {}
            expected.append(("turn/steer", FIRST if first == PEER else PEER))
        else:
            assert self.lanes is None
        self.verify_delivery(expected, running=True)


def observe_lanes(config):
    app = create_app(config)
    Concurrent.lanes = app.state.operation_executor.message_lanes
    return app


if __name__ == "__main__":
    with patch("runtime_pair_targets.create_app", observe_lanes):
        run_single(Concurrent, "delivery_race_pair.mjs", __doc__)
