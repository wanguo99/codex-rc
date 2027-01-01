"""022 A. Observe the new event stream and in-page abort signal independently of the first run."""

import argparse
import os
from pathlib import Path

from candidate_controls import bound
import order_023
import quota_original_022 as base

JOBS = {"resume": "quota_original_022_resume.mjs"}


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=JOBS, help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.browsers = args.browsers.resolve(strict=True)
    if args.case:
        # Keep the base runner digest in both receipts.
        raise SystemExit(bound(base.run, CASES=JOBS)(args))
    launch = bound(order_023.launch, __file__=__file__, JOBS=JOBS, source=base.sources)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers))
