"""Check task details, native turn handoff and late clarification receipts on isolated services."""

import argparse
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fe11_report_pair import progress
from plan_child_pair import ChildTarget
from plan_entries_pair import EntryTarget
from plan_follow_pair import FollowTarget
from plan_navigation_pair import NavigationTarget
from plan_parent_pair import ParentTarget
from single_target import run

READS = {
    "entries": EntryTarget,
    "navigation": NavigationTarget,
    "parent": ParentTarget,
    "child": ChildTarget,
}
CASES = (*READS, "follow", "start", "steer")


async def views(home, binary, narrow, case):
    running = case == "steer"
    env = {
        "RC_FE11_TASK_VIEWS": case,
        "RC_FE11_TASK_PROMPT": progress(active=running),
        "FE8_START_ACTIVE": str(int(running)),
        "FE8_OBSERVE_EARLY_WAIT": "0",
    }
    output = StringIO()
    hosts = []

    def factory(root):
        if case in ("start", "steer"):
            from plan_clarification_pair import ClarificationTarget

            target = ClarificationTarget
        else:
            target = FollowTarget if case == "follow" else READS[case]

        class Current(target):
            def verify(self, mode):
                if case == "follow":
                    super().verify(mode)
                else:
                    super().verify(mode, require_current=True)

        host = Current(root)
        if case in ("start", "steer"):
            host.progress = env["RC_FE11_TASK_PROMPT"]
        hosts.append(host)
        return host

    try:
        with patch.dict(os.environ, env), redirect_stdout(output):
            await run(home, binary, narrow, factory, "fe11_task_views_pair.mjs")
        report = json.loads(output.getvalue())
        (host,) = hosts

        def check(ident, valid, scope):
            assert valid, ident
            ref = f"scripts/frontend_acceptance/fe11_task_views_pair.py:{sys._getframe(1).f_lineno}"
            report["serviceChecks"] = [{"id": ident, "check": ref, "scope": scope}]

        expected = [] if case in READS else ["turn/start" if case == "start" else "turn/steer"]
        actual = [row["method"] for row in host.frames if row.get("method", "").startswith("turn/")]
        check(
            "FE11.task_views.native",
            not host.responses and actual == expected,
            f"夹具检查 {case} 原生读取范围、状态和轮次调用 {expected}，没有审批应答或重复提交",
        )
    except Exception:
        if output.getvalue():
            partial = json.loads(output.getvalue())
            partial.setdefault("failed", "native")
            print(json.dumps(partial, ensure_ascii=False))
        raise
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    executable = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with TemporaryDirectory(prefix="fe11-") as directory:
        asyncio.run(views(Path(directory), executable, args.narrow, args.case))
