"""Observe genuine catalogue pages and revoke only the first of two synthetic registrations."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile
from uuid import uuid4

from plan_target import PlanTarget, READS
from runtime_pair import probe
from runtime_pair_targets import Scenario, Target, server, wait_for_active_catalog
from rust_fixture import ACTIVE, SAVED, login


class Catalogue(PlanTarget):
    sequence = ("revoke",)

    def __init__(self, home):
        super().__init__(home)
        self.extra = str(uuid4())
        self.saved.add(self.extra)
        self.first = str(uuid4())
        self.last = str(uuid4())
        self.running = False

    def meta(self, thread):
        result = super().meta(thread)
        if thread == self.extra:
            result["name"] = "alpha continuation"
        return result

    async def rpc(self, ws, method, params):
        if method == "thread/list" and "includedThreadIds" not in params:
            cursor = params.get("cursor")
            if cursor == self.first:
                return {"data": [self.meta(self.extra)], "nextCursor": self.last}
            if cursor is None:
                return {"data": [self.meta(ACTIVE), self.meta(SAVED)], "nextCursor": self.first}
            return {"data": []}
        if method == "thread/items/list" and params["threadId"] == self.extra:
            return {"data": []}
        return await super().rpc(ws, method, params)

    async def advance(self, step):
        assert step == "revoke"
        await self.scenario.perform(step)


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        alpha = await stack.enter_async_context(Catalogue(home / "alpha").listen())
        beta = await stack.enter_async_context(Target(home / "beta", "beta").listen())
        hosts = (alpha, beta)
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        url = f"https://127.0.0.1:{port}"
        client = await stack.enter_async_context(login(url, root, password))
        alpha.scenario = Scenario(client, hosts)
        await alpha.scenario.enroll()
        if not binary:
            await wait_for_active_catalog(stack, client, url, root, alpha.scenario.targets.values())
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "catalog_validation_pair.mjs",
            narrow=narrow,
        )
        assert alpha.observed == ["revoke"]
        assert [p["cursor"] for p in alpha.calls("thread/list") if p.get("cursor")] == [alpha.first] * 4
        for h in hosts:
            assert h.auth and set(h.paths) == {h.expected_path}
            assert h.loaded == {ACTIVE} and {ACTIVE, SAVED} <= h.saved
            assert all(c == "/usr/bin/id -u" for c in h.commands)
            assert all(p["currentAccountOnly"] and not p["archived"] for p in h.calls("thread/list"))
            assert all(p["threadId"] == ACTIVE for p in h.calls("thread/resume"))
            assert not h.unexpected and not h.responses
            assert {f.get("method") for f in h.frames} <= READS


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-page-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow))
