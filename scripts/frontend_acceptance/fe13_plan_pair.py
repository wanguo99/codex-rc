"""Run one positive checklist contract against an isolated Python or supplied Rust build.

The negative Rust checks remain in the original FE11 commands. Never infer
success from the implementation language or replace a failed service response.
"""

import argparse
import asyncio
from functools import partial
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fe11_plan_pair import PlanUpdates
from fe11_report_pair import ReportTarget
from plan_stages_pair import StageTarget
from single_target import run


def rows(count, size=12):
    return [
        {
            "step": str(index).rjust(size - 1, "段") + "🔎",
            "status": "inProgress" if index == count else "completed",
        }
        for index in range(1, count + 1)
    ]


class PlanLimits(StageTarget):
    sequence = (
        "n100",
        "n101",
        "n499",
        "n500",
        "n501",
        "s4096",
        "s4097",
        "total",
        "excess",
        "empty",
        "spaces",
        "status",
        "malformed",
        "recovery",
        "repeat",
    )

    async def advance(self, step):
        if step.startswith("n"):
            items = rows(int(step[1:]))
        elif step in ("s4096", "s4097"):
            items = rows(1, int(step[1:]))
        elif step in ("total", "excess"):
            items = rows(50, 4000)
            if step == "excess":
                items[-1]["step"] += "尾"
        elif step in ("recovery", "repeat"):
            items = rows(2)
        else:
            items = {
                "empty": [],
                "spaces": [{"step": " \t　", "status": "pending"}],
                "status": [{"step": "输入", "status": "unsupported"}],
                "malformed": [None],
            }[step]
        await self.emit("turn/plan/updated", turnId=self.turn, plan=items)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--case", choices=("stages", "limits", "report", "timeout"), required=True)
    options = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Use an unprivileged Python with assertions enabled")
    binary = options.rust_binary.resolve(strict=True) if options.rust_binary else None
    profile = "timeout" if options.case == "timeout" else "strict"
    if options.case == "limits":
        factory, script = PlanLimits, "fe13_limits_pair.mjs"
    elif options.case == "stages":
        factory, script = PlanUpdates, "fe11_plan_pair.mjs"
    else:
        factory, script = partial(ReportTarget, legacy_rust=False, profile=profile), "fe11_report_pair.mjs"
    with (
        TemporaryDirectory(prefix="fe13-") as folder,
        patch.dict(os.environ, {"RC_FE13_PLAN": "current", "RC_FE11_PROFILE": profile}),
    ):
        asyncio.run(run(Path(folder), binary, options.narrow, factory, script))


if __name__ == "__main__":
    main()
