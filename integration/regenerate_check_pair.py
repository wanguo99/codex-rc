"""A disposable active thread with an existing plan and exactly one synthetic regeneration."""

import asyncio
import json
import os
from pathlib import Path
import tempfile
from uuid import UUID


def verify_dispatch(calls, active, turn, prompt, count):
    """The first message must steer this turn, never start or modify a different task."""
    assert len(calls) == count
    for data in calls:
        operation = data["clientUserMessageId"]
        assert str(UUID(operation)) == operation
        assert data == {
            "clientUserMessageId": operation,
            "threadId": active,
            "expectedTurnId": turn,
            "input": [{"type": "text", "text": prompt}],
        }


def main():
    # Never accept an endpoint, selected account or real target from the caller.
    variant = os.environ.get("RC_REGEN_TEST")
    if (
        not __debug__
        or not os.geteuid()
        or Path(__file__).parent.name != "frontend_acceptance"
        or os.environ.get("HOME") != "/r"
        or variant not in ("invalid", "replacement")
    ):
        raise SystemExit("Use regenerate_check.py in its private namespace")

    from fe11_report_pair import ReportTarget, progress
    from rust_fixture import ACTIVE, TURN
    from single_target import run

    prompt = progress(active=True, regenerate=True)

    class Active(ReportTarget):
        prompts = (prompt,)

        def __init__(self, home):
            super().__init__(home, legacy_rust=False, profile="strict")
            # The original report test sends three messages to reach this state.
            # Start with the native fixture's own active turn and no previous message.
            self.running = True
            self.sequence = self.active_sequence = ("default", "steps", "cancelled", variant)
            self.observed_counts = []

        def checkpoint(self, count):
            assert self.running and self.turn == TURN and self.mode == "default"
            assert self.sent == ["default"] * count
            verify_dispatch(self.calls("turn/steer"), ACTIVE, TURN, prompt, count)
            self.observed_counts.append(len(self.calls("turn/steer")))

        async def advance(self, step):
            self.checkpoint(int(step == variant))
            if step != "cancelled":
                await super().advance(step)

        def verify(self, mode):
            assert mode == "python"
            self.verify_reads({"turn/steer"})
            assert self.loaded == {ACTIVE} and not self.calls("thread/goal/get")
            self.checkpoint(1)
            counts = {
                method: len(self.calls(method))
                for method in (
                    "turn/start",
                    "turn/steer",
                    "thread/goal/set",
                    "thread/goal/clear",
                    "thread/settings/update",
                    "config/read",
                    "config/value/write",
                    "update_plan",
                )
            }
            with Path("/r/native.json").open("x") as out:
                json.dump({"counts": counts, "steers": self.observed_counts}, out)

    with tempfile.TemporaryDirectory() as home:
        asyncio.run(run(Path(home), None, False, Active, "regenerate_check_pair.mjs"))


if __name__ == "__main__":
    main()
