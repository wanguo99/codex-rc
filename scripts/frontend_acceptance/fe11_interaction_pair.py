"""Require current dual-client decisions and async questions on either isolated backend."""

import argparse
import asyncio
from functools import partial
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from interaction_approvals_pair import ApprovalTarget, cases
from interaction_async_answers_pair import AnswerTarget
from interaction_async_pair import AsyncTarget
from single_target import run

APPROVALS = ("mcp", "writeStdin")
SCENARIOS = (*APPROVALS, "topics", "popup", "inline")


async def exercise(home, binary, narrow, case):
    if case in APPROVALS:
        rows = list(cases(case, bool(binary), require_full=True))
        assert len(set(row[0] for row in rows)) == len(rows)
        assert all(row[0].startswith("W18-") and row[2] and row[3] for row in rows)
        settings = json.dumps({"family": case, "section": case, "rows": rows})
        with patch.dict(os.environ, {"RC_TEST_APPROVAL_SERIES": settings}):
            target = partial(ApprovalTarget, family=case, rows=rows)
            await run(home, binary, narrow, target, "interaction_approvals_pair.mjs")
        return
    target = (
        AsyncTarget
        if case == "topics"
        else partial(AnswerTarget, inline=case == "inline", rust=bool(binary), require_answers=True)
    )
    with patch.dict(os.environ, {"RC_TEST_SYNTHETIC_PANEL": case}):
        await run(home, binary, narrow, target, "fe11_interaction_pair.mjs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=SCENARIOS, required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    executable = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with TemporaryDirectory(prefix="fe11-") as directory:
        asyncio.run(exercise(Path(directory), executable, args.narrow, args.case))
