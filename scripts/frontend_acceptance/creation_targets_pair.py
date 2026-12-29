"""Recheck preselection, models and directory choices while two isolated SSH targets change."""

import argparse
import asyncio
from contextlib import AsyncExitStack, suppress
import os
from unittest.mock import patch
from pathlib import Path
import tempfile

from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, Target, server
from rust_fixture import ACTIVE, SAVED, login


class ChoiceTarget(Target):
    def __init__(self, home, label):
        super().__init__(home, label)
        self.running = False

    def meta(self, thread):
        return dict(super().meta(thread), cwd="/workspace/" + self.title)

    async def rpc(self, ws, method, params):
        if method == "model/list":
            return {
                "data": [
                    {
                        "model": "choice-" + self.title,
                        "displayName": "Choice " + self.title,
                        "supportedReasoningEfforts": [{"reasoningEffort": "medium", "description": "Normal"}],
                    }
                ]
            }
        return await super().rpc(ws, method, params)

    def verify_reads(self, mode, *, require_current=False):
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
            "model/list",
        }
        calls = self.calls("model/list")
        assert bool(calls) == (mode == "python" or require_current)
        assert all(call == {"includeHidden": False, "limit": 100} for call in calls)


async def rotate(marker, scenario):
    while not marker.stat().st_size:
        await asyncio.sleep(0.025)
    assert marker.read_bytes() == b"."
    await scenario.perform("offline")
    await asyncio.sleep(0.4)
    # Reuse the runtime fixture's rotation of alpha's disposable SSH password,
    # including its checks that stale disconnect and credential removal fail.
    return await scenario.perform("rotate")


async def run(home, binary, narrow, *, require_current=False):
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(ChoiceTarget(home / label, label).listen()) for label in LABELS
        ]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        scenario = Scenario(client, hosts)
        await scenario.enroll()
        marker = home / "rotate"
        marker.touch(mode=0o600)
        with patch.dict(os.environ, {"FE4_ROTATE_MARKER": str(marker)}):
            task = asyncio.create_task(rotate(marker, scenario))
            try:
                await probe(
                    "rust" if binary else "python",
                    port,
                    root / "tls.crt",
                    password,
                    "fe11_creation_pair.mjs" if require_current else "creation_targets_pair.mjs",
                    narrow=narrow,
                )
                renewed = await asyncio.wait_for(task, 10)
                assert renewed["epoch"] != scenario.old
            finally:
                if not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
        scenario.validate()
        for host in hosts:
            host.verify_reads("rust" if binary else "python", require_current=require_current)
        if require_current:
            return hosts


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
