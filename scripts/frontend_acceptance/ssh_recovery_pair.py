"""Recovery after login, password replacement and authenticated socket handshakes.

Only private loopback SSH doubles and the associated disposable registry are
used. A second startup never reuses anything outside this temporary directory.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack
import os
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch

import runtime_pair_targets as fixtures
from rust_cli import start
from ssh_fixture import Target, enroll, login, probe, success, verify_host


async def exercise(home, binary):
    names = ("healthy", "manual") if binary else ("healthy", "manual", "forced", "stale")
    async with AsyncExitStack() as stack:
        hosts = {}
        for i, name in enumerate(names):
            hosts[name] = await stack.enter_async_context(Target(home / str(i), name).listen())
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts.values()))
        pin.chmod(0o600)
        server = await stack.enter_async_context(AsyncExitStack())
        app = None
        original_create = fixtures.create_app

        def capture(config):
            nonlocal app
            app = original_create(config)
            return app

        with patch.object(fixtures, "create_app", capture):
            port, root, password = await server.enter_async_context(fixtures.server(home, pin, binary))
        url = f"https://127.0.0.1:{port}"
        reader = await stack.enter_async_context(login(url, root, password))
        eligible = await enroll(reader, hosts["healthy"])
        manual = await enroll(reader, hosts["manual"])
        response = success(
            await reader.post(
                "targets/" + manual["targetId"] + "/disconnect",
                json={"connectionEpoch": manual["connectionEpoch"]},
            )
        )
        assert response["state"] == "offline" and response["manuallyDisconnected"]
        payload = [{"previous": eligible["connectionEpoch"]}]
        if binary:
            # Restart only this disposable service with the same state and keys.
            await server.aclose()
            with patch.dict(os.environ, {"HOME": str(home), "PATH": os.environ["PATH"]}, clear=True):
                initial = stack.enter_context(start(binary, home / "fixture.toml"))
            assert not initial
        else:
            # No user disconnect flag: simulate release of this isolated
            # in-memory transport, leaving the verified binding intact.
            await app.state.connections.stop(eligible["targetId"])
            original = secrets.token_urlsafe(30)
            user = app.state.repository.create_user("forced-member", fixtures.hash_password(original))
            async with login(url, root, original, user="forced-member") as member:
                for name in ("forced", "stale"):
                    await enroll(member, hosts[name])
            replacement = secrets.token_urlsafe(30)
            reset = success(
                await reader.post(
                    "admin/users/" + user["id"] + "/temporary-password", json={"password": replacement}
                )
            )
            assert reset["accepted"]
            hosts["stale"].password = secrets.token_urlsafe(30)
            payload.append({"temporary": replacement})
        # The owner still has a valid web session. Ordinary reads alone must
        # neither wake the released endpoint nor override manual disconnect.
        assert success(await reader.get("auth/session"))["authenticated"]
        assert all(r["connectionState"] != "online" for r in success(await reader.get("targets"))["items"])
        for name, record in (("healthy", eligible), ("manual", manual)):
            data = success(await reader.get("targets/" + record["targetId"] + "/status"))
            assert data["state"] != "online" and bool(data.get("manuallyDisconnected")) == (name == "manual")
        assert all(len(host.auth) == 1 for host in hosts.values())
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "ssh_recovery_pair.mjs",
            synthetic_ssh=payload,
        )
        assert not success(await reader.get("auth/session"))["authenticated"]
        for name, host in hosts.items():
            verify_host(host)
            assert host.auth == [(host.login, "password")] * (1 if name == "manual" else 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = options.rust_binary.resolve(strict=True) if options.rust_binary else None
    try:
        with tempfile.TemporaryDirectory(prefix="fe3-recovery-") as directory:
            asyncio.run(exercise(Path(directory), binary))
    except Exception as error:
        raise SystemExit(f"Recovery fixture failed: {type(error).__name__}") from None
