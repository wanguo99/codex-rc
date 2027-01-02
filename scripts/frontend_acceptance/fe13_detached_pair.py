"""Check detached preflight, held revalidation and retry cancellation on a synthetic Python target."""

from delivery_preflight_pair import Qualification
from single_target import run_single


class Detached(Qualification):
    def __init__(self, home):
        super().__init__(home, active=False)

    def verify(self, mode):
        assert mode == "python"
        super().verify(mode)


if __name__ == "__main__":
    run_single(Detached, "fe13_detached_pair.mjs", __doc__)
