"""Observe one pending request across dock and inline reads without answering it.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/interaction_reads_pair.py
Repeat with --narrow or --rust-binary PATH embedding the identical frontend.
"""

from interaction_pair import InteractionTarget
from single_target import run_single


class ReadOnlyPending(InteractionTarget):
    async def stage(self, action):
        assert action == "withdraw" and not self.steps and self.pending
        assert not self.responses
        self.steps.append(action)
        await self.resolve()

    def verify(self, mode):
        self.verify_exchange(("withdraw",), [])


if __name__ == "__main__":
    run_single(ReadOnlyPending, "interaction_reads_pair.mjs", __doc__)
