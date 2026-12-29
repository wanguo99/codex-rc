"""Require dual-device approval details and versioned questions against a synthetic target."""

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

from interaction_context_pair import ContextTarget
from interaction_forms_pair import EXPECTED, FormTarget
from single_target import run

CASES = {"context": ContextTarget, "forms": FormTarget}


async def panels(home, binary, narrow, case):
    hosts = []

    def factory(root):
        host = CASES[case](root)
        hosts.append(host)
        return host

    output = StringIO()
    try:
        with patch.dict(os.environ, {"RC_FE11_PANEL": case}), redirect_stdout(output):
            await run(home, binary, narrow, factory, "fe11_panels_pair.mjs")
        report = json.loads(output.getvalue())
        (host,) = hosts

        def check(ident, valid, scope):
            assert valid, ident
            ref = f"scripts/frontend_acceptance/fe11_panels_pair.py:{sys._getframe(1).f_lineno}"
            report["serviceChecks"] = [{"id": ident, "check": ref, "scope": scope}]

        if case == "forms":
            check(
                "FE11.forms.native",
                len(host.responses) == 9 and host.responses == EXPECTED,
                "原生端按原始请求依次收到五次拒绝和四次完整回答。保密题与同号换题均没有旧答复",
            )
        else:
            check(
                "FE11.context.native",
                bool(host.calls("thread/items/read")) and not host.responses,
                "核实原生端确实重查缺失的文件变更项，全部合成请求由夹具撤下，未向任何设备提交审批",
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
        asyncio.run(panels(Path(directory), executable, args.narrow, args.case))
