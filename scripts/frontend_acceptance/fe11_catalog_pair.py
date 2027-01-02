"""Require current archive, rename and read-only catalog capabilities on either private backend."""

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

from batch_pair import ArchiveTarget
from catalog_batch_recovery_pair import LostTarget
from catalog_batch_round_pair import RoundTarget
from catalog_inspection_pair import InspectionTarget
from catalog_manage_pair import MenuTarget
from catalog_review_pair import ReviewTarget
from catalog_search_pair import SearchTarget
from single_target import run

CASES = {
    "batch": (ArchiveTarget, ["archive"]),
    "round": (RoundTarget, ["archive", "archive", "unarchive", "unarchive"]),
    "recovery": (LostTarget, ["archive", "archive"]),
    "manage": (MenuTarget, ["name/set", "unarchive"]),
    "review": (ReviewTarget, ["name/set"]),
    "search": (SearchTarget, []),
    "inspection": (InspectionTarget, []),
}


async def catalog(home, binary, narrow, case):
    target, expected = CASES[case]
    output = StringIO()
    verified = []

    class Current(target):
        def verify(self, mode):
            super().verify(mode, require_current=True)
            actions = []
            for frame in self.frames:
                method = frame.get("method", "")
                assert not method.startswith("turn/") and method not in ("thread/start", "thread/delete")
                if method in {"thread/archive", "thread/unarchive", "thread/name/set"}:
                    actions.append(method.split("/", 1)[1])
            verified.append(actions)

    try:
        with patch.dict(os.environ, {"RC_FE11_CATALOG": case}), redirect_stdout(output):
            await run(home, binary, narrow, Current, "fe11_catalog_pair.mjs", active_catalog=case == "search")
        report = json.loads(output.getvalue())

        def check(ident, valid, scope):
            assert valid, ident
            ref = f"scripts/frontend_acceptance/fe11_catalog_pair.py:{sys._getframe(1).f_lineno}"
            report["serviceChecks"] = [{"id": ident, "check": ref, "scope": scope}]

        check(
            "FE11.catalog.native",
            verified == [expected],
            f"原生夹具核对 {case} 的参数、读取范围、终态和操作序列 {expected}，未创建、删除或启动任务",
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
        asyncio.run(catalog(Path(directory), executable, args.narrow, args.case))
