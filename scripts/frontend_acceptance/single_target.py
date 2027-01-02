"""Run a single pinned, isolated SSH target for a browser pair."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile

from runtime_pair import probe
from runtime_pair_targets import server, wait_for_active_catalog
from rust_fixture import ENROLL, login, success


async def run(home, binary, narrow, factory, script, *, active_catalog=False):
    async with factory(home / "alpha").listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            url = f"https://127.0.0.1:{port}"
            async with login(url, root, password) as client, AsyncExitStack() as stack:
                record = success(await client.post(ENROLL, json={**host.enrollment(), "label": host.account}))
                assert record["state"] == "online" and record["connectionEpoch"]
                if active_catalog and not binary:
                    binding = {"target": record["targetId"], "epoch": record["connectionEpoch"]}
                    await wait_for_active_catalog(stack, client, url, root, [binding])
                await probe(
                    "rust" if binary else "python",
                    port,
                    root / "tls.crt",
                    password,
                    script,
                    narrow=narrow,
                )
                host.verify("rust" if binary else "python")


def run_single(factory, script, description, *, active_catalog=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-session-") as directory:
        asyncio.run(run(Path(directory), binary, args.narrow, factory, script, active_catalog=active_catalog))
