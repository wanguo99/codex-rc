"""Read-only account-shape checks with three independent, synthetic SSH targets."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile

from runtime_pair import probe
from runtime_pair_targets import Target, server
from rust_fixture import ACTIVE, ENROLL, login, success


ACCOUNTS = {
    "signed-out": {"account": None, "requiresOpenaiAuth": True},
    "api-key": {"account": {"type": "apiKey"}, "requiresOpenaiAuth": False},
    # Not a signed-out response. There is no usable user/workspace identity
    # and no unique active account in the read-only native session catalog.
    "unverified": {"account": {"type": "chatgpt"}},
}


class QuotaTarget(Target):
    def __init__(self, home, label):
        super().__init__(home, label)
        self.saved = {ACTIVE}

    async def rpc(self, ws, method, params):
        if method == "account/read":
            return ACCOUNTS[self.title]
        if method == "accountSession/list":
            return {"activeSessionId": None, "sessions": []}
        if method == "account/rateLimits/read":
            if self.title == "api-key":
                # Independent synthetic quota input, not a claim about what
                # quotas are usually available for a given account type.
                return {
                    "rateLimitsByLimitId": {
                        "group": {
                            "limitName": "合成窗口",
                            "primary": {"usedPercent": 37, "windowDurationMins": 20},
                            "secondary": {"windowDurationMins": 60},
                        }
                    },
                    "rateLimits": {"limitId": "ignored", "primary": {"usedPercent": 94}},
                }
            if self.title == "signed-out":
                return {"rateLimits": {"limitId": "empty", "primary": {"windowDurationMins": 60}}}
            return {}
        if method == "collaborationMode/list":
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(cmd == "/usr/bin/id -u" for cmd in self.commands)
        assert self.saved == self.loaded == {ACTIVE}
        assert not self.unexpected and not self.responses
        assert self.calls("account/read") and all(
            p == {"refreshToken": False} for p in self.calls("account/read")
        )
        if self.title == "unverified":
            assert not self.calls("thread/items/list")
            assert self.calls("accountSession/list")
            assert all(p == {"refreshWorkspaceMetadata": False} for p in self.calls("accountSession/list"))
        else:
            assert not self.calls("accountSession/list")
        allowed = {"initialize", "initialized", "account/read", "accountSession/list"}
        if mode == "python" or self.title != "unverified":
            allowed.update(
                {
                    "thread/loaded/list",
                    "thread/list",
                    "thread/read",
                    "thread/resume",
                    "thread/items/list",
                    "thread/turns/list",
                    "collaborationMode/list",
                    "account/rateLimits/read",
                }
            )
            assert self.calls("thread/list")
            assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(f.get("method") in allowed for f in self.frames)
        assert self.calls("account/rateLimits/read") == ([{}] if mode == "python" else [])


async def run(home, binary, narrow):
    mode = "rust" if binary else "python"
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(QuotaTarget(home / label, label).listen()) for label in ACCOUNTS
        ]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        for host in hosts:
            result = await client.post(ENROLL, json={**host.enrollment(remember=False), "label": host.title})
            if binary and host.title == "unverified":
                assert result.status_code == 409 and result.json().get("code") == "NATIVE_ACCOUNT_CHANGED"
            else:
                data = success(result)
                assert data["state"] == "online" and data["connectionEpoch"]
        await probe(mode, port, root / "tls.crt", password, "quota_pair.mjs", narrow=narrow)
        for host in hosts:
            host.verify(mode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe8-quota-") as directory:
        asyncio.run(run(Path(directory), binary, args.narrow))
