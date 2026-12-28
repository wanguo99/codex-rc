"""Scan two pinned synthetic catalogs and prohibit any historical resume or task write."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile
from uuid import uuid4

from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, Target, server, wait_for_active_catalog
from rust_fixture import ACTIVE, SAVED, login
from task_fixture_pair import READS


ARCHIVED = str(uuid4())


class ScanTarget(Target):
    async def rpc(self, ws, method, params):
        if method == "thread/list" and params["archived"]:
            item = {**self.meta(ARCHIVED), "name": self.account + " archived"}
            allowed = ARCHIVED in params.get("includedThreadIds", [ARCHIVED])
            return {"data": [item] if allowed else []}
        return await super().rpc(ws, method, params)


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(ScanTarget(home / label, label).listen()) for label in LABELS
        ]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        url = f"https://127.0.0.1:{port}"
        client = await stack.enter_async_context(login(url, root, password))
        scenario = Scenario(client, hosts)
        await scenario.enroll()
        if not binary:
            await wait_for_active_catalog(stack, client, url, root, scenario.targets.values())
        previous = [len(host.calls("thread/loaded/list")) for host in hosts]
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "catalog_scan_pair.mjs",
            narrow=narrow,
        )
        for host, start in zip(hosts, previous, strict=True):
            assert host.auth and set(host.paths) == {host.expected_path}
            assert host.loaded == {ACTIVE} and host.saved == {ACTIVE, SAVED}
            assert not host.responses and not host.unexpected
            assert len(host.calls("thread/loaded/list")) > start
            assert not {f.get("method") for f in host.frames} - READS - {"thread/unsubscribe"}
            assert all(p["threadId"] == ACTIVE for p in host.calls("thread/resume"))
            assert any(p["archived"] for p in host.calls("thread/list")) == (not binary)
            assert all(p["currentAccountOnly"] for p in host.calls("thread/list"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-scan-") as directory:
        asyncio.run(run(Path(directory), binary, args.narrow))
