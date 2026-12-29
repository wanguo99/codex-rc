"""Two real browser actions race on the same synthetic approval. Only one native decline is valid."""

from interaction_pair import EXPECTED, InteractionTarget
from single_target import run_single


class CompetingTarget(InteractionTarget):
    async def stage(self, action):
        assert action == "declined" and self.pending is None and self.responses == EXPECTED[:1]
        self.steps.append(action)

    def verify(self, mode):
        self.verify_exchange(("declined",), EXPECTED[:1])


if __name__ == "__main__":
    run_single(CompetingTarget, "competing_pair.mjs", __doc__)
