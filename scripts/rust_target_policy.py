"""Offline Python reference for P1-01. No external endpoint or SSH key input."""

import asyncio
from dataclasses import replace
import os
from pathlib import Path
import secrets
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import asyncssh
import httpx
from fastapi import HTTPException

from codex_rc.passwords import hash_password
from codex_rc.server import config as server_config, first_use_ssh
from codex_rc.server.config import ServerConfig
from codex_rc.server.ownership import SocketInventory, activate_inventory
from codex_rc.server.ssh_connector import ApprovedSSHBinding, SSHEndpoint
from codex_rc.server.trusted_hosts import canonical_host_key, load_trusted_hosts, read_host_file
from codex_rc.server.web import create_app
from rust_diff import check
from rust_fixture import success

MAX_BYTES = 256 * 1024
ORIGIN = "https://127.0.0.1:6202"


def rejects(action, *args):
    try:
        action(*args)
    except ValueError:
        return
    raise AssertionError("invalid deployment input accepted")


def inventory(root: Path, key):
    path = root / "fixture-pins"
    record = f"192.0.2.11 {key}\n[192.0.2.12]:2222 {key}\n#"
    path.write_bytes(record.encode().ljust(MAX_BYTES, b" "))
    path.chmod(0o644)
    pins = load_trusted_hosts(path)
    check(len(pins) == 2, "exact file budget")
    rejects(read_host_file, path, os.geteuid() + 1)
    rejects(load_trusted_hosts, root)
    link = root / "fixture-link"
    link.symlink_to(path)
    rejects(load_trusted_hosts, link)
    for mode in (0o620, 0o602):
        path.chmod(mode)
        rejects(load_trusted_hosts, path)
    path.chmod(0o600)
    path.write_bytes(b"#" * (MAX_BYTES + 1))
    rejects(load_trusted_hosts, path)
    path.write_bytes(b"#\xff")
    rejects(load_trusted_hosts, path)

    owner, workspace = str(uuid4()), str(uuid4())
    manifest = root / "fixture.toml"
    text = f'''[[hosts]]
id="machine"
endpoints=["192.0.2.11","[192.0.2.12]:2222"]
[[sockets]]
id="control"
host="machine"
user_id="{owner}"
workspace_id="{workspace}"
linux_user="worker"
paths=["/fixture/control","/fixture/alias"]
#'''
    manifest.write_bytes(text.encode().ljust(MAX_BYTES, b" "))
    manifest.chmod(0o600)
    policy = SocketInventory.read(manifest, pins)
    for (address, port), path in zip(pins, ("/fixture/control", "/fixture/alias"), strict=True):
        binding = ApprovedSSHBinding(address, port, "worker", path, key)
        status, _, item = policy.assess(binding, owner, workspace)
        check(status == "confirmed" and item.socket_id == "control", "canonical alias")
        check(
            policy.assess(binding, owner, str(uuid4()))[:2] == ("conflict", "owner_mismatch"),
            "workspace boundary",
        )
    for bad in (
        text.replace("192.0.2.11", "192.0.2.13"),
        text.replace("/fixture/alias", "/fixture/control"),
        text.replace(owner, "not-a-uuid"),
        text.replace('control"', 'Bad!"', 1),
        text.replace(',"[192.0.2.12]:2222"', "") + '\n[[hosts]]\nid="other"\nendpoints=["[192.0.2.12]:2222"]',
        text.ljust(MAX_BYTES + 1),
    ):
        manifest.write_text(bad)
        rejects(SocketInventory.read, manifest, pins)


def configuration(root, key):
    endpoint = ("2001:db8::1", 22, "worker")
    SSHEndpoint(*endpoint, "/" + "a" * 106)
    SSHEndpoint(*endpoint, "/" + "字" * 35)
    for invalid in ("/", "//fixture", "/fixture/../a", "/fixture/./a", "/x\nz", "/" + "字" * 36):
        rejects(SSHEndpoint, *endpoint, invalid)
    for address, port, login in (
        ("0.0.0.0", 22, "u"),
        ("host", 22, "u"),
        ("224.0.0.1", 22, "u"),
        ("::1", 0, "u"),
        ("::1", 22, "root"),
    ):
        rejects(SSHEndpoint, address, port, login, "/fixture/s")
    win = ApprovedSSHBinding.windows_default("192.0.2.40", 22, "FiXture", key)
    check(
        win.windows and win.username == "fixture" and win.socket_path == "windows-default",
        "fixed Windows login",
    )
    rejects(ApprovedSSHBinding.windows_default, "192.0.2.40", 22, "domain\\user", key)

    config = ServerConfig(
        root / "policy.sqlite3", secrets.token_bytes(32), frozenset({ORIGIN}), root, root, root
    )
    direct = replace(
        config,
        ssh_direct_only=True,
        ssh_first_use_networks=("10.0.0.0/8",) * 8,
        ssh_auto_first_use_networks=("192.168.0.0/16",) * 8,
    )
    rejects(lambda: replace(direct, ssh_direct_only=False))
    with patch.object(server_config, "sys", SimpleNamespace(platform="win32")):
        rejects(lambda: replace(direct))
    for values in (
        ("192.168.0.0/16",) * 9,
        ("192.0.2.0/24",),
        ("127.0.0.0/8",),
        ("10.0.0.1/24",),
        ("::1/128",),
    ):
        rejects(lambda: replace(direct, ssh_auto_first_use_networks=values))
    return config


async def policies(config, key):
    """In-process ASGI policy variants. No TCP listener and no transport factory."""
    password = secrets.token_urlsafe(24)
    windows_key = canonical_host_key(asyncssh.generate_private_key("ssh-ed25519").export_public_key())
    for direct in (False, True):
        active = (
            replace(
                config,
                ssh_direct_only=True,
                ssh_auto_first_use_networks=("10.0.0.0/8",),
                ssh_hosts={("192.0.2.11", 22): key},
                windows_ssh_hosts={("192.0.2.40", 22): windows_key},
            )
            if direct
            else config
        )
        app = create_app(active)
        runtime = app.state.connections

        def forbidden(*args, **kwargs):
            raise AssertionError("unexpected transport")

        runtime.transport_factory = forbidden
        if not direct:
            app.state.repository.bootstrap_admin("worker", hash_password(password))
        try:
            async with httpx.AsyncClient(
                base_url=ORIGIN + "/api/v2/",
                headers={"origin": ORIGIN},
                transport=httpx.ASGITransport(app=app),
            ) as client:
                version = success(await client.get("auth/session"))["loginVersion"]
                success(
                    await client.post(
                        "auth/login",
                        headers={"X-RC-Login": version},
                        json={"username": "worker", "password": password},
                    )
                )
                view = success(await client.get("auth/session"))
                client.headers["X-RC-Device"] = view["deviceId"]
                expected = dict(
                    selfService=direct,
                    canRememberPassword=False,
                    directOnly=direct,
                    windowsAvailable=direct,
                    firstUseAvailable=direct,
                )
                check(success(await client.get("enrollment-policy")) == expected, "policy without vault")
                request = dict(
                    label="Proposal",
                    address="2001:db8::1",
                    port=2222,
                    linuxUser="worker",
                    socketPath="/fixture/s",
                )
                if not direct:
                    for bad in ("relative", "/a/../b", "/" + "字" * 36):
                        check(
                            (
                                await client.post("environment-requests", json=request | {"socketPath": bad})
                            ).status_code
                            == 422,
                            "invalid proposal",
                        )
                    check(
                        success(await client.post("environment-requests", json=request))["requestId"],
                        "IPv6 proposal",
                    )
                    continue
                check(
                    (await client.post("environment-requests", json=request)).status_code == 409,
                    "direct-only proposal",
                )
                endpoint = dict(address="192.0.2.40", port=22, linuxUser="worker")
                check(
                    success(await client.post("ssh-host-check", json=endpoint))["sshPlatform"] == "windows",
                    "configured Windows",
                )
                activate_inventory(app.state.repository, SocketInventory({"hosts": [], "sockets": []}, {}))
                expected.update(windowsAvailable=False, firstUseAvailable=False)
                check(success(await client.get("enrollment-policy")) == expected, "active inventory")
                check(
                    (await client.post("ssh-host-check", json=endpoint)).status_code == 403, "Windows blocked"
                )
        finally:
            await runtime.close()


async def budgets(root, public):
    """Use a fake clock and blocked, purely in-memory responses for all H044 limits."""
    policy = first_use_ssh.FirstUseSSH(root / "no-pins", ("10.0.0.0/8",))
    gate = asyncio.Event()
    count = 0

    async def held(*args, **kwargs):
        nonlocal count
        count += 1
        await gate.wait()
        return public

    async def request(i):
        owner = SimpleNamespace(user_id=str(i), workspace_id="fixture", device_id="browser")
        try:
            await policy.discover(owner, ("10.0.0.1", 22), "worker", set())
        except HTTPException as error:
            return error.status_code
        return 200

    with (
        patch.object(policy, "permits", return_value=True),
        patch.object(first_use_ssh, "monotonic", return_value=1000) as clock,
        patch.object(first_use_ssh.asyncssh, "get_server_host_key", side_effect=held) as fake,
    ):
        async with asyncio.timeout(3):
            running = [asyncio.create_task(request(i)) for i in range(4)]
            try:
                while count < 4:
                    await asyncio.sleep(0)
                check(await request(4) == 429 and count == 4, "global concurrent limit")
                running[0].cancel()
                await asyncio.gather(running[0], return_exceptions=True)
                check(
                    len(policy.probing) == 3 and await request(1) == 429 and count == 4,
                    "per-user concurrency",
                )
            finally:
                gate.set()
                await asyncio.gather(*running, return_exceptions=True)
            check(all(t.result() == 200 for t in running[1:]) and not policy.probing, "concurrency release")
            for i in range(8):
                for _ in range(3 if i < 4 else 4):
                    check(await request(i) == 200, "remaining budget")
                if i == 0:
                    check(await request(i) == 429 and count == 7, "four per user including cancellation")
            clock.return_value = 1299.999
            check(await request(9) == 429 and count == 32, "global 32 before expiry")
            clock.return_value = 1300
            fake.side_effect = OSError("fixture")
            check(await request(0) == 502 and not policy.probing, "failure releases slot at boundary")
            fake.side_effect = held
            check(await request(0) == 200 and count == 33 and len(policy.attempts) == 2, "300 second window")


async def reference(root):
    public = asyncssh.generate_private_key("ssh-ed25519").convert_to_public()
    key = canonical_host_key(public.export_public_key())
    inventory(root, key)
    config = configuration(root, key)
    await policies(config, key)
    await budgets(root, public)
    print(
        "PASS Python only: file and inventory limits, endpoint and policy matrix, simulated H044 budget",
        flush=True,
    )
