"""P1-03. Compare SSH trust sources and publication using only isolated fixtures.

No live deployment settings, SSH user files or keys are accepted as input.
The positive first-use lookup and service-account cases are Python mocks.
Candidate HTTP checks never use an address eligible for first-use discovery.
"""

import argparse
import asyncio
from base64 import b64encode

from dataclasses import replace
import hmac
import os
from pathlib import Path
import pwd
import secrets
import socket
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import asyncssh

from codex_rc.domain import Conflict
from codex_rc.passwords import hash_password
from codex_rc.server import config
from codex_rc.server.config import SelfSSHConfig, ServerConfig, initialize_private_directory
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.web import create_app
from fixture_tls import certificate
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_rust
from rust_fixture import login, success
from rust_target_publish import publication
from test_rust_accounts import rotate
from test_rust_target_requests import no_ssh, reference_login, valid_id

PROBE = "ssh-host-check"


def synthetic_key():
    return asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()


def host_token(value):
    salt = secrets.token_bytes(20)
    token = hmac.digest(salt, value.encode(), "sha1")
    return f"|1|{b64encode(salt).decode()}|{b64encode(token).decode()}"


def sources(root):
    check(Path.home() == root / "HOME", "private home required")
    user = Path.home() / ".ssh" / "known_hosts"
    user.parent.mkdir(mode=0o700)
    key, other, win = synthetic_key(), synthetic_key(), synthetic_key()
    custom = host_token("[192.0.2.10]:2222")
    revoked = host_token("192.0.2.15")
    user.write_text(f"""{custom} {key}
192.0.2.11,192.0.2.16 {key}
192.0.2.12 {key}
@revoked 192.0.2.12 {key}
192.0.2.13 {key}
192.0.2.13 {other}
192.0.2.* {key}
192.0.2.15 {key}
@revoked {revoked} {key}
[127.0.0.1]:2222 {key}
192.0.2.17 {other}
@revoked 192.0.2.17 {other}
192.0.2.18 {other}
192.0.2.20 {key}
@revoked 192.0.2.2? {key}
[2001:db8::20]:2222 {key}
""")
    linux = root / "configured"
    windows = root / "windows"
    linux.write_text(f"192.0.2.17 {key}\n127.0.0.1 {other}\n")
    windows.write_text(f"192.0.2.18 {win}\n")
    for path in (user, linux, windows):
        path.chmod(0o600)
    return user, linux, windows


async def public_api(owner):
    policy = success(await owner.get("enrollment-policy"))
    check(
        all(policy[k] for k in ("directOnly", "selfService", "windowsAvailable", "firstUseAvailable")),
        "direct sources",
    )

    async def probe(address, port):
        return await owner.post(PROBE, json=dict(address=address, port=port, linuxUser="worker"))

    for address, port, platform in (
        ("192.0.2.10", 2222, "linux"),
        ("192.0.2.11", 22, "linux"),
        ("192.0.2.16", 22, "linux"),
        ("192.0.2.17", 22, "linux"),
        ("192.0.2.18", 22, "windows"),
        ("2001:db8::20", 2222, "linux"),
    ):
        response = success(await probe(address, port))
        check(
            response == dict(sshPlatform=platform, confirmationId=None, fingerprint=None),
            "exact existing platform",
        )
    for address, port in (
        ("192.0.2.10", 22),
        ("192.0.2.11", 2222),
        ("192.0.2.12", 22),
        ("192.0.2.13", 22),
        ("192.0.2.14", 22),
        ("192.0.2.15", 22),
        ("192.0.2.20", 22),
        ("127.0.0.1", 2222),
    ):
        result = await probe(address, port)
        check(result.status_code == 403 and "x-rc-stub" not in result.headers, "untrusted pin excluded")
        if address in ("192.0.2.12", "192.0.2.13", "192.0.2.15", "192.0.2.20"):
            check(
                result.json()["detail"] == "该地址已有独立的 SSH 主机信任配置，请核对配置。",
                "no fallback after conflict",
            )


def service_account(app, root, view, local_key):
    registry = app.state.services.registry
    direct = registry.direct_hosts
    with registry.repo.db() as db:
        digest = db.execute(
            "SELECT digest FROM web_sessions WHERE device_id=?", (view["deviceId"],)
        ).fetchone()[0]
    identity = registry.repo.identity(digest)
    endpoint = ("127.0.0.1", 22)
    path = root / "local.sock"
    account = SimpleNamespace(pw_name="service", pw_uid=os.geteuid())
    binding = ApprovedSSHBinding(*endpoint, account.pw_name, str(path), local_key)
    with (
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock,
        patch.object(pwd, "getpwnam", return_value=account),
        patch.object(pwd, "getpwuid", return_value=account),
    ):
        sock.bind(str(path))
        path.chmod(0o600)
        grant = SelfSSHConfig(endpoint, path)

        def configured(setting):
            return TargetRegistry(registry.repo, direct_hosts=direct, self_ssh=setting)

        for candidate, entry in (
            (None, binding),
            (grant, replace(binding, socket_path=str(root / "other.sock"))),
            (grant, replace(binding, username="alias")),
        ):
            try:
                configured(candidate).check_enrollment(identity, entry)
            except Conflict:
                continue
            raise AssertionError("unverified service account or Socket")
        check(configured(grant).check_enrollment(identity, binding) is None, "account and Socket grant")


async def discovery(app, owner, view):
    registry = app.state.services.registry
    first = registry.direct_hosts.first_use
    endpoint = dict(address="10.23.4.9", port=22, linuxUser="worker")
    key = asyncssh.generate_private_key("ssh-ed25519")
    lookup = AsyncMock(return_value=key)
    # The network predicate was tested independently. Never bind or connect
    # to the numeric address used to model first-use discovery.
    with (
        patch.object(first, "permits", side_effect=lambda addr: addr == ("10.23.4.9", 22)),
        patch.object(asyncssh, "get_server_host_key", lookup),
    ):
        check(
            (await owner.post(PROBE, json=endpoint | {"password": "synthetic-invalid-field"})).status_code
            == 422,
            "strict probe shape",
        )
        lookup.assert_not_awaited()
        result = success(await owner.post(PROBE, json=endpoint))
        check(
            result["fingerprint"] == key.get_fingerprint()
            and result["sshPlatform"] == "linux"
            and valid_id(result["confirmationId"]),
            "first-use fingerprint",
        )
        check(
            lookup.await_args.kwargs["server_host_key_algs"] == ["ssh-ed25519"]
            and lookup.await_args.kwargs["config"] is None,
            "only host key",
        )
        for failure in (TimeoutError, OSError):
            lookup.side_effect = failure
            check(
                (await owner.post(PROBE, json=endpoint)).status_code == 502,
                "no confirmation on lookup failure",
            )
        check(len(first.confirmations) == 1, "failed lookups do not create a challenge")
        held = asyncio.Event()
        release = asyncio.Event()

        async def waiting(*args, **kwargs):
            held.set()
            await release.wait()
            return key

        lookup.side_effect = waiting
        task = asyncio.create_task(owner.post(PROBE, json=endpoint))
        try:
            await asyncio.wait_for(held.wait(), 3)
            registry.repo.revoke(view["user"]["id"], view["deviceId"])
            release.set()
            rejected = await task
            check(
                rejected.status_code in (401, 403)
                and not {"confirmationId", "fingerprint"} & rejected.json().keys(),
                "authorization changed during discovery",
            )
        finally:
            release.set()
            await asyncio.gather(task, return_exceptions=True)
        check(
            not first.probing and not first.pins and not first.path.exists(),
            "no new trust persisted",
        )
        with registry.repo.db() as db:
            for table in ("targets", "approved_bindings", "connection_attempts", "target_passwords"):
                check(not db.execute(f"SELECT 1 FROM {table}").fetchone(), "probe must not enroll")


async def reference(root, dist):
    user, linux, windows = sources(root)
    state = root / "state"
    initialize_private_directory(state)
    certificate(state)
    local_key = synthetic_key()
    env = dict(
        CODEX_RC_CENTRAL_DIR=str(state),
        CODEX_RC_SSH_DIRECT_ONLY="1",
        CODEX_RC_SSH_KNOWN_HOSTS=str(linux),
        CODEX_RC_WINDOWS_SSH_KNOWN_HOSTS=str(windows),
        CODEX_RC_SSH_FIRST_USE_NETWORKS="10.23.4.0/24",
    )
    with (
        patch.dict(os.environ, env),
        patch.object(config, "load_system_loopback_key", return_value=local_key),
        patch.object(pwd, "getpwuid", return_value=SimpleNamespace(pw_dir=str(root / "service"))),
    ):
        cfg = replace(ServerConfig.from_env(), frontend=dist)
    check(
        cfg.ssh_hosts["127.0.0.1", 22] == local_key and cfg.ssh_user_known_hosts == user,
        "system key priority and private home",
    )
    if sys.platform == "linux":
        check(
            cfg.self_ssh.endpoint == ("127.0.0.1", 22)
            and cfg.self_ssh.socket == root / "service/.codex/app-server-control/app-server-control.sock",
            "service SSH uses the pinned loopback and account home",
        )
    app = create_app(cfg)
    app.state.connections.transport_factory = no_ssh
    password = secrets.token_urlsafe(24)
    app.state.repository.bootstrap_admin("admin", hash_password(password))
    try:
        with patch.object(asyncssh, "connect", no_ssh), patch.object(asyncssh, "get_server_host_key", no_ssh):
            async with reference_login(app, password) as owner:
                view = success(await owner.get("auth/session"))
                await public_api(owner)
                service_account(app, root, view, local_key)
                await discovery(app, owner, view)
    finally:
        await app.state.connections.close()
    print("PASS Python private user pins, system key and service-account scope, mocked discovery", flush=True)


async def candidate(root, binary):
    sources(root)
    port = free_port()
    profile = root / "test.toml"
    profile.write_text(f"""port={port}
config_dir="state"
ssh_direct_only=true
ssh_known_hosts="configured"
windows_ssh_known_hosts="windows"
ssh_first_use_networks=["10.23.4.0/24"]
""")
    profile.chmod(0o600)
    with start_rust(root, port, binary) as (initial, cert, _):
        async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as owner:
            await rotate(owner, initial, secrets.token_urlsafe(24))
            await public_api(owner)
    print("PASS Rust private user pins and exact host admission", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    dist = args.dist.resolve(strict=True)
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(candidate(Path(tmp), binary) if binary else reference(Path(tmp), dist))
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(publication(Path(tmp), binary, dist))
    finish()
