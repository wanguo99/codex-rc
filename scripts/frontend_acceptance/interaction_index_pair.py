"""Pending index errors and recovery in the real clients with controlled GETs.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/interaction_index_pair.py
Repeat with --case errors|busy, --narrow or --rust-binary PATH embedding the same frontend.
"""

from interaction_pair import InteractionTarget, revised
from task_fixture_pair import run_cases

STEPS = ("retire", "draft", "end")


class IndexTarget(InteractionTarget):
    def __init__(self, home, _case):
        super().__init__(home)

    async def stage(self, action):
        assert action == STEPS[len(self.steps)] and not self.responses
        self.steps.append(action)
        if action == "draft":
            assert self.pending is None
            self.pending = revised("Index note?", "index-note")
            self.pending["params"]["questions"][0].update(isOther=True, options=[])
            await self.broadcast(self.pending)
        else:
            assert self.pending
            await self.resolve()

    def verify(self, _mode):
        self.verify_exchange(STEPS, [])


if __name__ == "__main__":
    run_cases(IndexTarget, "interaction_index_pair.mjs", __doc__, ("errors", "busy"))
