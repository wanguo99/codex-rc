"""W19-357/358. Change the synthetic peer mode after a real command preflight."""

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
from plan_modes_pair import ModeTarget
from rust_fixture import ACTIVE
from single_target import run


class ConflictTarget(ModeTarget):
    sequence = ("default", "plan", "default")

    def verify(self, mode):
        assert mode == "python"
        self.verify_reads()
        assert self.loaded == {ACTIVE} and not self.running and self.mode == "default"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Use an unprivileged interpreter with assertions enabled")
    output = StringIO()
    checks = []
    hosts = []

    def factory(home):
        host = ConflictTarget(home)
        hosts.append(host)
        return host

    def check(ident, valid, scope):
        assert valid, ident
        ref = f"scripts/frontend_acceptance/fe13_plan_refusal_pair.py:{sys._getframe(1).f_lineno}"
        checks.append({"id": ident, "check": ref, "scope": scope})

    try:
        with (
            TemporaryDirectory(prefix="p-") as home,
            patch.dict(os.environ, RC_FE13_PLAN_PROMPT=progress()),
            redirect_stdout(output),
        ):
            asyncio.run(run(Path(home), None, args.narrow, factory, "fe13_plan_refusal_pair.mjs"))
        (host,) = hosts
        check(
            "FE13.refusal.native",
            not host.calls("turn/start")
            and not host.calls("turn/steer")
            and not host.calls("thread/settings/update")
            and not host.responses,
            "同一会话按序切换普通、讨论、普通。仅有允许的原生读取，没有新轮、追加、设置写入或审批答复。",
        )
    finally:
        if output.getvalue():
            result = json.loads(output.getvalue())
            if not checks:
                result.setdefault("failed", "native")
            print(json.dumps(dict(result, serviceChecks=checks), ensure_ascii=False))


if __name__ == "__main__":
    main()
