"""Run adjacent B/D probes with the reviewed 012 registry fixture."""

import sys

import current_goals
import paired
from batch import read_pins, require
from candidate_controls import bound
from frontend_increment import reviewed

REGISTRY = "b3a3df6de7a3ed8633bc6b8dd6f7600859a5ab073303bc2ec98c4529ab5e166c"


def run(args):
    pins, _ = reviewed("012")
    require(read_pins(args.pins) == pins and set(args.groups) <= set("BD"), "Expected 012 B/D")
    # The helper appended in 012 only escapes literal URLs for one-shot routes.
    common = current_goals.COMMON | {"registry_fixture.mjs": REGISTRY}
    select = bound(current_goals.select_goals, COMMON=common)
    return bound(paired.run, select_goals=select)(args)


if __name__ == "__main__":
    sys.exit(bound(paired.cli, run=run)())
