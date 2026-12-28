"""FE11 two-client scenario for services that publish same-key question revisions."""

from interaction_pair import InteractionTarget
from single_target import run_single


if __name__ == "__main__":
    run_single(InteractionTarget, "fe11_clients_pair.mjs", __doc__)
