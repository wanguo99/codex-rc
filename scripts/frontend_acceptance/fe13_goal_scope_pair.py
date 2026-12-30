"""Two synthetic targets sharing one native thread ID. Only the browser sees a changed H045."""

import argparse
import asyncio
from contextlib import AsyncExitStack, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from goal_limits_pair import Limits
from goal_plan_pair import PROPOSAL
from runtime_pair import probe
from runtime_pair_targets import server
from rust_fixture import ACTIVE, ENROLL, TURN, login, success
from task_fixture_pair import THREAD


async def run(home, narrow):
    alpha = Limits(home / "alpha", "permission")
    beta = Limits(home / "beta", "permission")
    beta.title = beta.account = "beta"
    beta.text = "beta paired message"
    beta.turns[TURN] = [{**PROPOSAL, "text": "第二台合成方案"}]
    beta.sequence = ()
    hosts = (alpha, beta)
    # Only alpha receives the two fixed notifications from plan_fixture.signal.
    async with beta.listen(), alpha.listen(), AsyncExitStack() as stack:
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, None))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        for host in hosts:
            state = success(await client.post(ENROLL, json={**host.enrollment(), "label": host.account}))
            assert state["state"] == "online" and state["connectionEpoch"]
        await probe("python", port, root / "tls.crt", password, "fe13_goal_scope_pair.mjs", narrow=narrow)
        for host, count in zip(hosts, (2, 1), strict=True):
            host.verify_reads()
            assert host.loaded == {ACTIVE} and host.pending is None and not host.running
            assert all(cmd == "/usr/bin/id -u" for cmd in host.commands)
            assert host.calls("thread/goal/get") == [THREAD] * count
            assert len(host.calls("thread/resume")) == 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("preview", "details"), required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--summary", action="store_true", help="Show the read-only H045 summary from F04-007")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    output = StringIO()
    checks = []
    try:
        with (
            TemporaryDirectory(prefix="g-") as home,
            patch.dict(os.environ, RC_GOAL_SCOPE=args.case, RC_GOAL_SUMMARY=str(int(args.summary))),
            redirect_stdout(output),
        ):
            asyncio.run(run(Path(home), args.narrow))
        checks.append(
            {
                "id": "FE13.goalScope.native",
                "scope": "原目标两次、另一目标一次目标读取，各接入一次。原生仅有预期只读流程，未设置或清除目标、改设置、发轮次或补充指令",
                "check": "scripts/frontend_acceptance/fe13_goal_scope_pair.py:"
                + str(sys._getframe().f_lineno),
            }
        )
    finally:
        if output.getvalue():
            result = json.loads(output.getvalue())
            if not checks:
                result.setdefault("failed", "native")
            print(
                json.dumps(
                    dict(result, case=args.case, summary=args.summary, serviceChecks=checks),
                    ensure_ascii=False,
                )
            )


if __name__ == "__main__":
    main()
