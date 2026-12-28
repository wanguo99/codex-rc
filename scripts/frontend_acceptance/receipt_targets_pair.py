"""Two independent targets with the same native thread and one unknown turn each.

Run --case switch|page|exact|review|same plus --narrow or --rust-binary PATH.
Only alpha is removed from this disposable account. Neither message is retried.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from interaction_pair import InteractionTarget
from receipt_history_pair import UnknownReceipt
from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, server
from rust_fixture import ACTIVE, login, success

CASES = ("switch", "page", "exact", "review", "same")


class DeviceTarget(UnknownReceipt):
    def __init__(self, root, label):
        super().__init__(root)
        self.account = self.title = label
        self.text = label + " paired message"


class IsolatedReceipts(Scenario):
    barrier = InteractionTarget.barrier

    def __init__(self, client, hosts, case):
        super().__init__(client, hosts)
        self.case = case
        self.errors = []
        self.steps = []
        self.order = ("peer", "revoke") if case in ("page", "exact") else ("revoke",)

    def verify_calls(self):
        for h in self.hosts:
            h.verify_delivery([("turn/start", h.account + " unanswered")], running=False)
        a, b = (h.calls("turn/start")[0]["clientUserMessageId"] for h in self.hosts)
        assert (a == b) == (self.case == "same")
        return a

    async def stage(self, action):
        assert self.order[len(self.steps)] == action
        self.steps.append(action)
        op = self.verify_calls()
        if action == "peer":
            # Verify the daemon did not start either turn before marking this
            # synthetic record reviewed. The browser still holds the old row.
            result = success(await self.client.post(self.path + "/operations/" + op + "/review", json={}))
            assert result["targetId"] == self.targets["alpha"]["target"]
            assert result["threadId"] == ACTIVE and result["operationId"] == op
            assert result["action"] == "message" and result["state"] == "unknown" and result["reviewed"]
        else:
            await self.perform(action)

    def verify(self):
        assert not self.errors and tuple(self.steps) == self.order
        self.verify_calls()


async def run(home, binary, narrow, case, factory, script):
    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(DeviceTarget(home / name, name).listen()) for name in LABELS]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        records = factory(client, hosts, case)
        await records.enroll()
        pipe = home / "steps.sock"
        await stack.enter_async_context(await asyncio.start_unix_server(records.barrier, path=pipe, limit=32))
        pipe.chmod(0o600)
        with patch.dict(os.environ, {"RC_TEST_INTERACTION_PIPE": str(pipe), "RC_TASK_SCENARIO": case}):
            await probe(
                "rust" if binary else "python",
                port,
                root / "tls.crt",
                password,
                script,
                narrow=narrow,
            )
        records.verify()


def run_targets(factory, script, description, cases):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--case", choices=cases, required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="rc-receipts-") as tmp:
        asyncio.run(run(Path(tmp), binary, args.narrow, args.case, factory, script))


if __name__ == "__main__":
    run_targets(IsolatedReceipts, "receipt_targets_pair.mjs", __doc__, CASES)
