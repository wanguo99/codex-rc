"""FE11 request and receipt checks against an isolated native peer.

Add --wait-report for a real sixty-second timeout. The separate
--observe-main-gap mode reproduces a da458a80 failure and only reports a gap.
"""

import argparse
import asyncio
from functools import partial
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from plan_generation_pair import ACTIVE_SEQUENCE, GenerationTarget, discussion
from single_target import run


def progress(*, active=False, regenerate=False):
    prefix = (
        "请按已确认的需求、方案和实际进度重新生成计划，可重新划分阶段。"
        if regenerate
        else "请按已确认的方案和实际进度核对计划，保持阶段原顺序。"
    )
    return (
        prefix + "请调用 update_plan，每个阶段一项，一次上报完整清单，即使进度未变也请重新上报。"
        "已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。"
        + ("从当前进度继续，每完成一个阶段就更新完整清单。" if active else "只核对进度，不启动开发。")
        + "工具不可用时请说明并在对话中列出进度。"
    )


class ReportTarget(GenerationTarget):
    prompts = (
        discussion("生成"),
        discussion("修订"),
        progress(),
        progress(active=True),
        progress(active=True, regenerate=True),
        progress(active=True, regenerate=True),
        progress(active=True),
    )

    def __init__(self, root, *, legacy_rust, profile):
        super().__init__(root)
        self.profile = profile
        self.legacy_rust = legacy_rust
        if not legacy_rust and profile != "observe-main-gap":
            self.active_sequence = (*ACTIVE_SEQUENCE, "repeat", "invalid", "replacement")

    async def advance(self, step):
        if step == "steps" and len(self.sent) == 3:
            assert self.running
        if step in ACTIVE_SEQUENCE:
            return await super().advance(step)
        if step == "repeat":
            return await super().advance("steps")
        assert step in {"invalid", "replacement"}
        rows = [{"step": "one", "status": "completed"}, {"step": "two", "status": "inProgress"}]
        await self.emit("turn/plan/updated", turnId=self.turn, plan=rows if step == "replacement" else [])

    def verify(self, mode):
        if self.legacy_rust:
            assert mode == "rust"
            count = 1
        elif self.profile == "observe-main-gap":
            count = 2
        else:
            count = 5 if self.profile == "timeout" else 4
        self.verify_sent(["plan", "plan", *(["default"] * count)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--wait-report", action="store_true")
    flags.add_argument("--observe-main-gap", action="store_true")
    options = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = options.rust_binary.resolve(strict=True) if options.rust_binary else None
    if binary and options.observe_main_gap:
        parser.error("The early-end reproduction requires da458a80 with its Python backend")
    profile = (
        "observe-main-gap" if options.observe_main_gap else "timeout" if options.wait_report else "strict"
    )
    factory = partial(ReportTarget, legacy_rust=bool(binary), profile=profile)
    with (
        TemporaryDirectory(prefix="fe11-") as directory,
        patch.dict(os.environ, {"RC_FE11_PROFILE": profile}),
    ):
        asyncio.run(run(Path(directory), binary, options.narrow, factory, "fe11_report_pair.mjs"))
