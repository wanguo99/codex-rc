"""Synthetic validation and ambiguous start result. Never dispatch an executable turn."""

from uuid import UUID

from codex_rc.server.goal_start import START_MESSAGE
from single_target import run_single
from task_fixture_pair import GoalTarget, THREAD, update


class Uncertain(GoalTarget):
    async def rpc(self, ws, method, params):
        if method == "turn/start":
            # The loopback fake records the one start and returns no turn.
            # No external native service, model or task is involved.
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        if backend == "rust":
            self.verify_scope(backend)
            return
        (start,) = self.calls("turn/start")
        operation = start["clientUserMessageId"]
        assert str(UUID(operation)) == operation
        self.verify_scope(
            backend,
            [
                update(objective="合成开工回执", status="active"),
                (
                    "turn/start",
                    {
                        **THREAD,
                        "clientUserMessageId": operation,
                        "input": [{"type": "text", "text": START_MESSAGE}],
                    },
                ),
            ],
        )
        assert self.calls("thread/queue/list") and not self.running


if __name__ == "__main__":
    run_single(Uncertain, "goal_uncertain_pair.mjs", __doc__)
