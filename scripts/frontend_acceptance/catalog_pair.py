"""Run a real two-target directory and cursor check with synthetic SSH peers."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile
from uuid import uuid4

from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, Target, server, wait_for_active_catalog
from rust_fixture import ACTIVE, SAVED, login

# Both peers intentionally share every raw thread ID. The next page repeats
# the previous boundary and carries only one new ID.
LAST = str(uuid4())


class CatalogTarget(Target):
    def __init__(self, root, label):
        super().__init__(root, label)
        self.saved.add(LAST)
        self.cursor = str(uuid4())

    def meta(self, thread):
        row = super().meta(thread)
        if thread == LAST:
            row["name"] = self.account + " second"
        return row

    async def rpc(self, ws, method, params):
        if method != "thread/list" or "includedThreadIds" in params:
            return await super().rpc(ws, method, params)
        assert params["currentAccountOnly"] and not params["archived"]
        cursor = params.get("cursor")
        assert cursor is None or cursor == self.cursor
        return {
            "data": [self.meta(k) for k in ([SAVED, LAST] if cursor else [ACTIVE, SAVED])],
            "nextCursor": None if cursor else self.cursor,
        }

    def verify_reads(self):
        assert self.loaded == {ACTIVE}
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(call["threadId"] == ACTIVE for call in self.calls("thread/resume"))
        assert not any(frame.get("method", "").startswith("turn/") for frame in self.frames)
        pages = [q for q in self.calls("thread/list") if "includedThreadIds" not in q]
        assert pages and any(q.get("cursor") == self.cursor for q in pages)


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(CatalogTarget(home / label, label).listen()) for label in LABELS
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
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "catalog_pair.mjs",
            narrow=narrow,
        )
        for host in hosts:
            host.verify_reads()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-catalog-") as directory:
        asyncio.run(run(Path(directory), binary, args.narrow))
