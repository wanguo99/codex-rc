"""Require the current positive contract while keeping the historical backend-specific cases."""

import argparse
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from activity_pair import ActivityTarget
from child_history_pair import Family
from receipt_parallel_pair import ParallelReceipts
from receipt_targets_pair import run as run_receipts
from single_target import run

SCRIPT = "fe11_capability_pair.mjs"
CASES = ("activity", "children", "receipts-distinct", "receipts-same")


class CurrentActivity(ActivityTarget):
    require_activity = True
    require_item_clock = True


class CurrentFamily(Family):
    require_children = True


async def compare(home, binary, narrow, case):
    if case.startswith("receipts-"):
        await run_receipts(home, binary, narrow, case.removeprefix("receipts-"), ParallelReceipts, SCRIPT)
    else:
        target = {"activity": CurrentActivity, "children": CurrentFamily}[case]
        await run(home, binary, narrow, target, SCRIPT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    executable = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with (
        TemporaryDirectory(prefix="fe11-") as directory,
        patch.dict(os.environ, {"RC_FE11_CAPABILITY": args.case}),
    ):
        asyncio.run(compare(Path(directory), executable, args.narrow, args.case))
