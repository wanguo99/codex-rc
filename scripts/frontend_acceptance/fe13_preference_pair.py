"""Use an isolated target to check slow and timed-out preference reads."""

from preference_races_pair import RaceTarget
from single_target import run_single


class PreferenceTarget(RaceTarget):
    def verify(self, mode):
        super().verify(mode)
        assert mode in {"python", "rust"} and not self.unexpected


if __name__ == "__main__":
    run_single(PreferenceTarget, "fe13_preference_pair.mjs", __doc__)
