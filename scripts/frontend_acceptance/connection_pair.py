"""Pair the browser's target details with an independent device and a disposable SSH fixture."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile

from runtime_pair import probe
from runtime_pair_targets import Target, server
from rust_fixture import ENROLL, login, success


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        host = await stack.enter_async_context(Target(home / "host", "detail").listen())
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        reader = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        state = success(await reader.post(ENROLL, json={**host.enrollment(), "label": "isolated-detail"}))
        path = "targets/" + state["targetId"]
        epoch = state["connectionEpoch"]
        assert state["state"] == "online" and epoch
        mode = "rust" if binary else "python"
        await probe(mode, port, root / "tls.crt", password, "connection_pair.mjs", narrow=narrow)
        after = success(await reader.get(path + "/status"))
        assert after["binding"]["hostFingerprint"] == host.key.get_fingerprint()
        assert after["binding"]["port"] == host.port and after["binding"]["linuxUser"] == host.login
        assert after["state"] == "online" and after["connectionEpoch"] != epoch and after["connectionEpoch"]
        assert not after["manuallyDisconnected"] and len(host.auth) == 2
        assert after["recoveryPolicy"] == "legacy"
        assert after["recoveryRevision"] == state["recoveryRevision"] + 3
        assert host.paths and set(host.paths) == {host.expected_path}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe3-detail-") as directory:
        asyncio.run(run(Path(directory), binary, args.narrow))
