"""Distinguish native storage, controlled browser delivery and actual preference re-reads."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile

from catalog_slots_pair import SlotTarget, seed
from plan_target import PlanTarget
from runtime_pair import probe
from runtime_pair_targets import Scenario, server
from rust_fixture import ACTIVE, SAVED, login, success
from task_fixture_pair import READS


class Controller(PlanTarget):
    sequence = ("revoke",)

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params["archived"]:
            return {"data": []}
        return await super().rpc(ws, method, params)

    async def advance(self, step):
        # Only the first synthetic target can be revoked and only once.
        await self.scenario.perform(step)


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        alpha = await stack.enter_async_context(Controller(home / "alpha").listen())
        beta = await stack.enter_async_context(SlotTarget(home / "beta", "beta", True).listen())
        hosts = (alpha, beta)
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        alpha.scenario = Scenario(client, hosts)
        await alpha.scenario.enroll()
        before = await seed(client, alpha.scenario, True)
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "catalog_receipts_pair.mjs",
            narrow=narrow,
        )
        assert alpha.observed == (["revoke"] if narrow else [])
        for h in hosts:
            assert h.auth and set(h.paths) == {h.expected_path}
            assert h.loaded == {ACTIVE} and h.saved == {ACTIVE, SAVED}
            assert all(p["threadId"] == ACTIVE for p in h.calls("thread/resume"))
            assert all(
                p["currentAccountOnly"] and (not p["archived"] or p["useStateDbOnly"])
                for p in h.calls("thread/list")
            )
            assert all(c == "/usr/bin/id -u" for c in h.commands)
            assert not h.unexpected and not h.responses
            assert {f.get("method") for f in h.frames} <= READS | {"thread/unsubscribe"}
            path, old = before[h.account]
            r = await client.get(path)
            if h is alpha and narrow:
                assert r.status_code in {403, 404}
            elif binary:
                assert success(r) == old
            else:
                now = success(r)
                assert now["revision"] == (2 if narrow else 14)
                assert now["data"]["pins"] == [ACTIVE]
                assert now["manualRanks"] == {ACTIVE: int(h is alpha)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-receipt-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow))
