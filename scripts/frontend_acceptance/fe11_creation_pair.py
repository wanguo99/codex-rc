"""Exercise current synthetic session creation, SFTP and directory selection without starting a turn."""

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

from common_paths_pair import CommonTarget
from creation_followup_pair import FollowupTarget
from creation_receipts_pair import CreationTarget
from creation_targets_pair import run as switch_targets
from directory_writes_pair import WriteTarget
from single_target import run

CASES = {
    "paths": (CommonTarget, 0),
    "targets": (None, 0),
    "receipts": (CreationTarget, 1),
    "followup": (FollowupTarget, 4),
    "directories": (WriteTarget, 1),
}


async def creation(home, binary, narrow, case):
    target, expected = CASES[case]
    output = StringIO()
    hosts = []

    def factory(root):
        class Current(target):
            def verify(self, mode):
                if case in ("followup", "paths"):
                    super().verify(mode, require_current=True)
                else:
                    super().verify(mode)

        host = Current(root)
        hosts.append(host)
        return host

    try:
        with patch.dict(os.environ, {"RC_FE11_CREATION": case}), redirect_stdout(output):
            if case == "targets":
                hosts.extend(await switch_targets(home, binary, narrow, require_current=True))
            else:
                await run(home, binary, narrow, factory, "fe11_creation_pair.mjs")
        report = json.loads(output.getvalue())

        def check(ident, valid, scope):
            assert valid, ident
            ref = f"scripts/frontend_acceptance/fe11_creation_pair.py:{sys._getframe(1).f_lineno}"
            report["serviceChecks"] = [{"id": ident, "check": ref, "scope": scope}]

        check(
            "FE11.creation.native",
            len(hosts) == (2 if case == "targets" else 1)
            and sum(len(host.calls("thread/start")) for host in hosts) == expected
            and all(
                not host.responses and not any(f.get("method", "").startswith("turn/") for f in host.frames)
                for host in hosts
            ),
            f"夹具核实 {case} 目标范围、原生调用与终态。创建 {expected} 次，没有启动轮次或代答",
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
        asyncio.run(creation(Path(directory), executable, args.narrow, args.case))
