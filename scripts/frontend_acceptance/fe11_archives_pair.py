"""Verify H080 archive read, pin state and in-page copy separately from H016 shortcut support."""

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

from list_preferences_pair import PreferencesTarget
from menu_copy_pair import CopyTarget
from single_target import run

CASES = {"pins": PreferencesTarget, "copy": CopyTarget}


async def archives(home, binary, narrow, case):
    target = CASES[case]
    output = StringIO()
    verified = []

    class Current(target):
        def verify(self, mode):
            super().verify(mode, require_archive=True)
            verified.append(
                any(p.get("archived") and p.get("currentAccountOnly") for p in self.calls("thread/list"))
            )

    try:
        with patch.dict(os.environ, {"RC_FE11_ARCHIVE": case}), redirect_stdout(output):
            await run(home, binary, narrow, Current, "fe11_archives_pair.mjs")
        report = json.loads(output.getvalue())

        def check(ident, valid, scope):
            assert valid, ident
            ref = f"scripts/frontend_acceptance/fe11_archives_pair.py:{sys._getframe(1).f_lineno}"
            report["serviceChecks"] = [{"id": ident, "check": ref, "scope": scope}]

        check(
            "FE11.archives.native",
            verified == [True],
            f"核对 {case} 实际读取当前账号归档，未恢复历史、创建、删除或启动任务",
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
        asyncio.run(archives(Path(directory), executable, args.narrow, args.case))
