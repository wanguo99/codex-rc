"""Exercise real per-target list ordering across two isolated authenticated browsers."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile

from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, Target, server
from rust_fixture import ACTIVE, SAVED, login


class RankTarget(Target):
    def __init__(self, home, label):
        super().__init__(home, label)
        self.running = False

    def verify_reads(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert not {j.get("method") for j in self.frames} - {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
            "thread/unsubscribe",
        }
        if mode == "python":
            checks = [
                p for p in self.calls("thread/list") if set(p.get("includedThreadIds", [])) == {ACTIVE, SAVED}
            ]
            assert len(checks) >= (3 if self.account == "alpha" else 2) and all(
                p["limit"] == 100 and p["useStateDbOnly"] for p in checks
            )


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(RankTarget(home / label, label).listen()) for label in LABELS
        ]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        await Scenario(client, hosts).enroll()
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "session_order_pair.mjs",
            narrow=narrow,
        )
        for host in hosts:
            host.verify_reads("rust" if binary else "python")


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
