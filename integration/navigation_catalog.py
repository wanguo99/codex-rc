"""Add the unchanged watch and backoff cases to the 013 and 015 selections."""

import sys

from batch import read_pins, require
from candidate_controls import bound
import current_catalog
import current_goals
from frontend_increment import reviewed
from navigation_012 import REGISTRY
import paired


def run(args):
    require(args.pins.stem in ("013", "015"), "Use the reviewed navigation batches")
    pins, _ = reviewed(args.pins.stem)
    require(read_pins(args.pins) == pins and set(args.groups) <= set("BD"), "Use B or D")
    registry = {"registry_fixture.mjs": REGISTRY}
    goals = bound(current_goals.select_goals, COMMON=current_goals.COMMON | registry)
    catalog = bound(current_catalog.select_catalog, SHARED=current_catalog.SHARED | registry)
    return bound(paired.run, select_goals=goals, select_catalog=catalog)(args)


if __name__ == "__main__":
    sys.exit(bound(paired.cli, run=run)())
