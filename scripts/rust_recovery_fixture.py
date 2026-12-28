"""Observe automatic SSH restoration with synthetic loopback targets and unmodified clocks."""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
import tempfile
from time import monotonic
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, success
from test_rust_online import OnlineHost


class AuthTimes(list):
    """Record only invocation times and the synthetic account/method, never credentials."""

    def __init__(self):
        super().__init__()
        self.times = asyncio.Queue()

    def append(self, item):
        self.times.put_nowait(monotonic())
        super().append(item)

    async def next(self, timeout=6):
        async with asyncio.timeout(timeout):
            return await self.times.get()


class Target(OnlineHost):
    def __init__(self, root):
        super().__init__(root)
        self.auth = AuthTimes()

    async def enroll(self, owner, remember=True):
        result = success(await owner.post(ENROLL, json=self.enrollment(remember)))
        self.base = "targets/" + result["targetId"]
        self.epoch = result["connectionEpoch"]
        await self.auth.next()
        check(result["state"] == "online" and self.epoch and len(self.auth) == 1, "verified target")

    async def status(self, owner):
        return success(await owner.get(self.base + "/status"))

    async def wait_for(self, owner, state, *, progress=None):
        async def ready():
            value = await self.status(owner)
            if value["state"] == state and (progress is None or value.get("progress") == progress):
                return value

        return await eventually(ready, seconds=6)

    async def online(self, owner):
        result = await self.wait_for(owner, "online")
        epoch = result["connectionEpoch"]
        check(epoch and epoch != self.epoch and not result["errorCode"], "fresh verified epoch")
        self.epoch = epoch
        return result

    async def lose(self):
        (primary,) = self.sockets - self.history
        before = monotonic()
        await primary.close()
        return before

    async def explicit(self, owner):
        reply = await owner.post(self.base + "/reconnect", json={"operationId": str(uuid4())})
        check(reply.status_code == 202, ("explicit reconnect", reply.status_code))
        await self.auth.next()
        await self.online(owner)


@asynccontextmanager
async def targets(root, count):
    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(Target(root / str(i)).listen()) for i in range(count)]
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pins.chmod(0o600)
        yield hosts
        for host in hosts:
            check(not host.calls("turn/start") and not host.responses, "unexpected native action")


def run(case, binary, dist):
    label = "Rust" if binary else "Python"
    print(label, case.__name__, flush=True)
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        root = Path(tmp)
        port = free_port()

        def server():
            return start_rust(root, port, binary) if binary else start_python(root, port, dist)

        asyncio.run(case(root, server, f"https://127.0.0.1:{port}"))
    print("PASS", label, case.__name__, flush=True)


def main(description, cases):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--candidate-only", action="store_true")
    parser.add_argument("--case", choices=list(cases))
    args = parser.parse_args()
    if args.candidate_only and not args.binary:
        parser.error("--candidate-only requires a Rust binary")
    binaries = [] if args.candidate_only else [None]
    if args.binary:
        binaries.append(args.binary.resolve(strict=True))
    for name, case in cases.items():
        if args.case is None or name == args.case:
            for binary in binaries:
                run(case, binary, args.dist.resolve(strict=True))
    finish()
