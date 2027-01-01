"""Compare workbench event coalescing with one and five authorized synthetic SSH targets."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile

from plan_target import READS
from runtime_pair import probe
from runtime_pair_targets import Target, server
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success


async def run(home, binary, narrow):
    labels = ("alpha",) if narrow else ("alpha", "beta", "gamma", "delta", "epsilon")
    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(Target(home / name, name).listen()) for name in labels]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        for index, host in enumerate(hosts):
            # Python permits four registrations per owner in a five-minute window.
            # Keep the real limit and the same enrolled credentials for this scenario.
            if not binary and index == 4:
                await asyncio.sleep(301)
            host.running = False
            record = success(await client.post(ENROLL, json={**host.enrollment(), "label": host.account}))
            assert record["state"] == "online" and record["connectionEpoch"]
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "refresh_queue_pair.mjs",
            narrow=narrow,
        )
        for host in hosts:
            assert host.auth and set(host.paths) == {host.expected_path}
            assert host.loaded == {ACTIVE} and host.saved == {ACTIVE, SAVED}
            assert not host.responses and not host.unexpected
            assert host.calls("thread/loaded/list") and not {f.get("method") for f in host.frames} - READS
            assert all(p["threadId"] == ACTIVE for p in host.calls("thread/resume"))
            assert all(p["currentAccountOnly"] and not p["archived"] for p in host.calls("thread/list"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe10-queue-") as directory:
        asyncio.run(run(Path(directory), binary, args.narrow))
