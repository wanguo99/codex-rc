"""Check current approval focus, changed questions, explicit cancellation and one queued delivery."""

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

from interaction_delivery_pair import DeliveryTarget
from interaction_dismissal_pair import DismissalTarget
from interaction_focus_pair import Focus
from interaction_queue_pair import QueueTarget
from interaction_revision_pair import RevisionTarget
from interaction_stack_pair import StackTarget
from single_target import run


class QueuedReply(DeliveryTarget):
    def verify(self, mode):
        super().verify(mode, require_delivery=True)


CASES = {
    "expand": Focus,
    "stack": StackTarget,
    "revision": RevisionTarget,
    "queue": QueueTarget,
    "dismissal": DismissalTarget,
    "coalesced": DismissalTarget,
    "delivery": QueuedReply,
}


async def pending(home, binary, narrow, case):
    hosts = []
    output = StringIO()

    def factory(root):
        host = CASES[case](root)
        hosts.append(host)
        return host

    env = {"RC_FE11_PENDING": case, "RC_TASK_SCENARIO": case}
    try:
        with patch.dict(os.environ, env), redirect_stdout(output):
            await run(home, binary, narrow, factory, "fe11_pending_pair.mjs")
        report = json.loads(output.getvalue())
        (host,) = hosts

        def check(ident, valid, scope):
            assert valid, ident
            ref = f"scripts/frontend_acceptance/fe11_pending_pair.py:{sys._getframe(1).f_lineno}"
            report["serviceChecks"] = [{"id": ident, "check": ref, "scope": scope}]

        expected = int(case == "delivery")
        check(
            "FE11.pending.native",
            not host.responses and not host.calls("turn/start") and len(host.calls("turn/steer")) == expected,
            f"原生端核对 {case} 完整事件顺序，无审批应答或新轮次。合成异步答复明确投递 {expected} 次",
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
    parser.add_argument("--case", choices=tuple(CASES), required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    executable = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with TemporaryDirectory(prefix="fe11-") as directory:
        asyncio.run(pending(Path(directory), executable, args.narrow, args.case))
