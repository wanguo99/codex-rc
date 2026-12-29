"""Two real workbenches and one synthetic active thread, with a pinned main web build."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import secrets
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_plan_history import Fixture, TURN


class PlanHost(Fixture):
    def meta(self, thread):
        return super().meta(thread) | {"name": "Plan fixture " + str(self.threads.index(thread))}

    async def rpc(self, ws, method, p):
        if method == "account/rateLimits/read":
            return {"rateLimits": {}}
        return await super().rpc(ws, method, p)


async def exercise(host, url, password, dist):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_plan_browser.mjs").resolve()),
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    thread = host.threads[0]
    first = [dict(step="初始阶段", status="inProgress")]
    large = [dict(step=f"新清单第{i + 1}项", status="completed") for i in range(100)]
    large.append(dict(step="核对末项", status="inProgress"))
    try:
        async with asyncio.timeout(100):
            digest = hashlib.sha256((dist / "index.html").read_bytes()).hexdigest()
            proc.stdin.write(json.dumps(dict(url=url, password=password, digest=digest)).encode())
            await proc.stdin.drain()
            proc.stdin.close()
            for stage, plan in [("initial", first), ("repeat", first), ("empty", []), ("large", large)]:
                check(await proc.stdout.readline() == (stage + "\n").encode(), ("browser stage", stage))
                if stage == "repeat":
                    (sent,) = host.calls("turn/steer")
                    check(
                        sent["threadId"] == thread
                        and sent["expectedTurnId"] == TURN
                        and "重新生成计划" in sent["input"][0]["text"],
                        "regeneration did not reach the active turn",
                    )
                await host.emit("turn/plan/updated", threadId=thread, turnId=TURN, plan=plan)
            check(await proc.stdout.readline() == b"rollover\n", "large checklist visible")
            await host.emit(
                "turn/completed", threadId=thread, turn=dict(id=TURN, status="completed", items=[])
            )
            await host.emit(
                "turn/started", threadId=thread, turn=dict(id="new", status="inProgress", items=[])
            )
            check(await proc.wait() == 0, "rollover")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    check(len(host.calls("turn/steer")) == 1 and not host.calls("turn/start"), "unexpected plan request")


async def run(root, binary, dist):
    port = free_port()
    check(port not in (7002, 8001), "reserved port")
    url = f"https://127.0.0.1:{port}"
    async with PlanHost(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, _):
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                link = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
                t = Target(actor, host, None, link)
                check(success(await t.resume(0, t.body()))["state"] == "confirmed", "initial attachment")
                await exercise(host, url, password, dist)
    print("PASS", "Rust" if binary else "Python", "two Chromium contexts, native reports and rollover")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--case", choices=("python", "rust"), action="append")
    args = parser.parse_args()
    for name in args.case or ("rust", "python"):
        candidate = args.binary.resolve(strict=True) if name == "rust" else None
        print("Checking", name, flush=True)
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), candidate, args.dist.resolve(strict=True)))
    finish()
