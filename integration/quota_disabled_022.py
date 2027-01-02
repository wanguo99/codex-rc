"""022 A INT-100. Use synthetic status responses against the pinned source and Chromium build."""

import argparse
import os
from pathlib import Path

from candidate_controls import bound
import order_023
import quota_original_022 as base

CASES = {"source": "quota_disabled_022.mjs", "browser": "quota_disabled_022_browser.mjs"}
FILES = base.FILES + (
    "src/app/RcApp.vue",
    "src/auth/sessionCoordinator.ts",
    "src/SessionStatusBar.vue",
    "src/QuotaDetailsDialog.vue",
)
verify = bound(base.verify, FILES=FILES)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=CASES, help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.browsers = args.browsers.resolve(strict=True)
    if args.case:
        raise SystemExit(bound(base.run, CASES=CASES, __file__=__file__, verify=verify)(args))
    launch = bound(order_023.launch, __file__=__file__, JOBS=CASES, source=base.sources)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers))
