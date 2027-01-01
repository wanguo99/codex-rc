"""Require current execution history with full pagination and scoped detail reads on both backends."""

import argparse
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from activity_earlier_pair import EarlierTarget
from activity_history_pair import HistoryTarget
from activity_outputs_pair import OutputTarget
from single_target import run

SCENARIOS = {"earlier": EarlierTarget, "history": HistoryTarget, "outputs": OutputTarget}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=SCENARIOS, required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    executable = args.rust_binary.resolve(strict=True) if args.rust_binary else None

    def factory(root):
        target = SCENARIOS[args.case](root)
        target.require_activity = True
        return target

    with (
        TemporaryDirectory(prefix="fe11-") as directory,
        patch.dict(os.environ, {"RC_FE11_ACTIVITY": args.case}),
    ):
        asyncio.run(run(Path(directory), executable, args.narrow, factory, "fe11_activity_pair.mjs"))
