"""Isolated target pair sharing the same thread and native request id.

Run with --case startup|burst|reconnect and optionally --narrow or --rust-binary PATH.
Only fixtures enrolled in a disposable account are disconnected or removed.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from interaction_pair import READS, InteractionTarget, revised
from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, Target, server
from rust_fixture import ACTIVE, SAVED, TURN, login

STEPS = {
    "startup": ("retire",),
    "burst": ("burst", "again"),
    "reconnect": ("late", "offline", "rotate", "revoke"),
}


class Scopes(Scenario):
    barrier = InteractionTarget.barrier

    def __init__(self, client, hosts, case):
        super().__init__(client, hosts)
        self.steps = STEPS[case]
        self.done = []
        self.errors = []

    async def stage(self, action):
        assert action == self.steps[len(self.done)]
        self.done.append(action)
        if action == "retire":
            await self.alpha.resolve()
        elif action in ("burst", "again", "late"):
            for target in (self.alpha,) if action == "late" else self.hosts:
                await target.emit(
                    "item/completed",
                    turnId=TURN,
                    item={"type": "agentMessage", "id": action, "text": "Synthetic " + action},
                )
        else:
            if action == "rotate":
                self.alpha.pending = revised("renewed question?")
            await self.perform(action)

    def verify(self):
        assert not self.errors and tuple(self.done) == self.steps
        self.validate()
        for host in self.hosts:
            assert all(
                frame.get("method") in READS
                and (
                    frame.get("params", {}).get("threadId", ACTIVE) == ACTIVE
                    or frame.get("method") in {"thread/turns/list", "thread/items/list"}
                    and frame["params"]["threadId"] == SAVED
                )
                for frame in host.frames
            )
            assert host.paths and set(host.paths) == {host.expected_path}


async def run(home, binary, narrow, case):
    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(Target(home / label, label).listen()) for label in LABELS]
        for host in hosts:
            host.pending = revised(host.account + " question?")
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        scopes = Scopes(client, hosts, case)
        await scopes.enroll()
        pipe = home / "steps.sock"
        await stack.enter_async_context(await asyncio.start_unix_server(scopes.barrier, path=pipe, limit=32))
        pipe.chmod(0o600)
        with patch.dict(os.environ, {"RC_TEST_INTERACTION_PIPE": str(pipe), "RC_TASK_SCENARIO": case}):
            await probe(
                "rust" if binary else "python",
                port,
                root / "tls.crt",
                password,
                "interaction_targets_pair.mjs",
                narrow=narrow,
            )
        scopes.verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--case", choices=tuple(STEPS), required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe7-pairs-") as tmp:
        asyncio.run(run(Path(tmp), binary, args.narrow, args.case))
