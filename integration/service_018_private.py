"""Run 018 service tests which manage their own network namespace or private container."""

import argparse
from pathlib import Path

from batch import require
from candidate_controls import bound
import service_018 as service
from service_018_extended import SEPARATE, catalog
from service_lab import PRIVATE

SUITES = (*PRIVATE, "soak")


def run(args):
    catalog()
    require(len(SUITES) == len(SEPARATE) and set(SUITES) == SEPARATE, "Review private test boundaries")
    args.suite = args.suite or SUITES
    return bound(service.run, reviewed=bound(service.reviewed, SUITES=SUITES))(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", required=True, choices=("C", "D"))
    parser.add_argument("--suite", action="append", choices=SUITES)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
