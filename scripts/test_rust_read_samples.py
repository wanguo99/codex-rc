"""Linux P0 sampling. Report loopback latency and memory of this test's child only."""

import argparse
import asyncio
from collections import Counter
import json
import math
from pathlib import Path
import secrets
import sys
import tempfile
from threading import get_native_id
import time

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SAVED, eventually, login, success, workbench
from test_rust_accounts import rotate
from test_rust_intent import IntentHost
from test_rust_reset_races import ping


# Separate the server's resident set from the browser, test process and builder.
def children():
    return set(Path(f"/proc/self/task/{get_native_id()}/children").read_text().split())


def usage(pid):
    check(pid in children(), "test process exited")
    child = Path("/proc") / pid
    values = {}
    for line in (child / "status").read_text().splitlines():
        key, _, rest = line.partition(":")
        if key in ("VmHWM", "VmRSS"):
            number, unit = rest.split()
            check(unit == "kB", "expected Linux KiB units")
            values[key] = int(number)
    check(len(values) == 2, "missing Linux process statistics")
    return dict(rssKiB=values["VmRSS"], highWaterKiB=values["VmHWM"], fds=len(list((child / "fd").iterdir())))


async def samples(client, host, target, *, snapshot):
    identifier = target["targetId"]
    path = "targets/" + identifier + ("/pending" if snapshot else "/threads")
    epoch = target["connectionEpoch"]

    async def read():
        started = time.perf_counter()
        reply = await client.get(path)
        elapsed = 1000 * (time.perf_counter() - started)
        result = success(reply)
        check(
            reply.status_code == 200 and result["epoch"] == epoch and result["targetId"] == identifier,
            "scope",
        )
        if snapshot:
            check(result["complete"] and not result["items"], "pending snapshot")
        else:
            check([t["id"] for t in result["threads"]] == [SAVED], "inert history")
        return elapsed

    await read()
    elapsed = []
    first = len(host.frames)
    for _ in range(25):
        elapsed.extend(await asyncio.gather(*(read() for _ in range(4))))
    wire = Counter(frame.get("method") for frame in host.frames[first:])
    check(set(wire) <= {"thread/list", "thread/loaded/list", "account/read"}, "unexpected native call")
    elapsed.sort()
    return dict(
        samples=len(elapsed),
        concurrency=4,
        upstream=dict(wire),
        milliseconds={
            f"p{q}": round(elapsed[math.ceil(q * len(elapsed) / 100) - 1], 3) for q in (50, 95, 99, 100)
        },
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with IntentHost(root).listen() as host:
        host.loaded.clear()
        host.saved = {SAVED}
        host.running = False
        host.pending = None
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        previous = children()
        with service as (initial, cert, _):
            (pid,) = children() - previous
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))

                # The initial catalog scan can finish after enrollment returns.
                async def scanned():
                    view = success(await actor.get("targets/" + target["targetId"] + "/pending"))
                    return view["complete"] and not view["items"]

                async with workbench(actor, url, cert.parent, actor.headers["X-RC-Device"]) as stream:
                    await ping(stream, 1)
                    await eventually(scanned)
                    result = {"side": "rust" if binary else "python", "ready": usage(pid)}
                    for key in ("snapshot", "history"):
                        result[key] = await samples(actor, host, target, snapshot=key == "snapshot")
                    result["after"] = usage(pid)
                check(
                    not host.responses and not host.calls("thread/resume") and not host.calls("turn/start"),
                    "read-only",
                )
        print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    check(sys.platform == "linux", "Linux procfs required")
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
