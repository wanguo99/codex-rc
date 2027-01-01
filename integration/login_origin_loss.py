"""Hold the application chunk unavailable on every attempt, including preload retries."""

import argparse
from pathlib import Path

from candidate_controls import bound
from goal_flows import replace_once
import login_origin as original
import login_origin_marker as marker

JOBS = {"C": ["login-chunk", "login-guard"]}
CUT = replace_once(marker.CUT, "},{times:1})", "})")
prepare = bound(marker.prepare, JOBS=JOBS, CUT=CUT)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=JOBS, help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    if args.case:
        raise SystemExit(bound(original.run, JOBS=JOBS, prepare=prepare)(args))
    launch = bound(original.launcher.launch, source=original.source, JOBS=JOBS, __file__=__file__)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers.resolve(strict=True)))
