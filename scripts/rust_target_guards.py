"""Python reference only. Mock local identity, address detection and host lookup."""

import errno
from ipaddress import ip_address
import pwd
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import asyncssh
from fastapi import HTTPException

from codex_rc.server import first_use_ssh, trusted_hosts
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.trusted_hosts import DirectSSHHosts, RemoteOnlySSHHosts, canonical_host_key
from rust_diff import check


def local(pinned, other):
    ordinary = ApprovedSSHBinding("127.0.0.1", 22, "ordinary", "/fixture/socket", pinned)
    alias = ApprovedSSHBinding("192.0.2.10", 22, "service", "/fixture/socket", pinned)
    assigned = ApprovedSSHBinding("192.0.2.11", 22, "unknown", "/fixture/socket", other)
    remote = ApprovedSSHBinding("192.0.2.12", 22, "service", "/fixture/socket", other)
    guard = DirectSSHHosts({("127.0.0.1", 22): pinned}, local_addresses={"192.0.2.11"})

    def account(name):
        if name == "unknown":
            raise KeyError
        return SimpleNamespace(pw_uid=1201 if name == "ordinary" else 1200)

    with patch.object(pwd, "getpwnam", account), patch.object(trusted_hosts.os, "geteuid", return_value=1200):
        check(guard.is_local(ordinary) and guard.allows_account(ordinary), "ordinary local account")
        for binding in (alias, assigned):
            check(
                guard.is_local(binding) and not guard.allows_account(binding), "service alias or unknown UID"
            )
        check(not guard.is_local(remote) and guard.allows_account(remote), "remote account")
    with patch.object(trusted_hosts, "sys", SimpleNamespace(platform="win32")):
        check(not guard.allows_account(ordinary), "reference Windows local restriction")


def windows(pinned, other):
    # This is the historical controller policy. Q09's Rust-only SID and
    # explicit local-owner exception requires its own Windows validation.
    address = "192.0.2.11"
    mapped = str(ip_address("::ffff:" + address))
    keys = {
        ("127.0.0.1", 22): pinned,
        ("192.0.2.10", 22): pinned,
        (address, 22): other,
        (mapped, 22): other,
        ("192.0.2.12", 22): other,
    }
    addresses = MagicMock(return_value={address})
    public = MagicMock(return_value=pinned)
    guard = RemoteOnlySSHHosts({}, keys, local_addresses=addresses, local_public_key=public)
    for (host, port), key in keys.items():
        binding = ApprovedSSHBinding.windows_default(host, port, "Worker", key)
        check(guard.allows(binding) == (host == "192.0.2.12"), "Windows remote pin and alias")
    remote = ApprovedSSHBinding.windows_default("192.0.2.12", 22, "worker", other)
    addresses.return_value = set()
    check(not guard.allows(remote), "unknown local address set")
    addresses.return_value = {address}
    public.side_effect = OSError
    check(not guard.allows(remote), "unavailable host identity")


async def remote_only(root, local_key, remote_key):
    policy = first_use_ssh.FirstUseSSH(root / "absent", ("10.23.4.0/24", "10.23.6.0/31"), ("10.23.8.1/32",))
    owner = SimpleNamespace(user_id=str(uuid4()), workspace_id=str(uuid4()), device_id=str(uuid4()))
    sock = MagicMock()

    def bind(endpoint):
        host, port = endpoint
        check(port == 0, "local probe port")
        if host == "10.23.4.3":
            return
        raise OSError(errno.EACCES if host == "10.23.4.4" else errno.EADDRNOTAVAIL, "fixture")

    sock.return_value.__enter__.return_value.bind.side_effect = bind
    lookup = AsyncMock(return_value=remote_key)
    # Replace this module's socket reference, never the event loop's selector.
    fake = SimpleNamespace(socket=sock, AF_INET=2, SOCK_STREAM=1)
    with (
        patch.object(first_use_ssh, "socket", fake),
        patch.object(first_use_ssh.asyncssh, "get_server_host_key", lookup),
    ):
        for endpoint in (
            ("127.0.0.1", 22),
            ("2001:db8::1", 22),
            ("192.0.2.1", 22),
            ("10.23.5.1", 22),
            ("10.23.4.0", 22),
            ("10.23.4.255", 22),
            ("10.23.4.2", 2222),
            ("10.23.4.3", 22),
            ("10.23.4.4", 22),
        ):
            try:
                await policy.discover(owner, endpoint, "worker", set())
            except HTTPException as exc:
                check(exc.status_code == 403, "excluded first-use endpoint")
            else:
                raise AssertionError("first-use exclusion")
        lookup.assert_not_called()
        check(not policy.attempts, "rejected endpoints do not consume quota")
        for ip in ("10.23.6.0", "10.23.6.1", "10.23.8.1"):
            check(policy.permits((ip, 22)), "private /31 and /32")
        endpoint = ("10.23.4.2", 22)
        lookup.return_value = local_key
        try:
            await policy.discover(
                owner, endpoint, "worker", {canonical_host_key(local_key.export_public_key())}
            )
        except HTTPException as exc:
            check(exc.status_code == 403 and not policy.confirmations, "loopback key alias")
        else:
            raise AssertionError("local public key reused")
        lookup.return_value = remote_key
        result = await policy.discover(owner, endpoint, "worker", set())
        check(
            result["sshPlatform"] == "linux" and result["confirmationId"] and lookup.await_count == 2,
            "mocked private discovery",
        )


async def reference_guards(root):
    local_key, remote_key = (asyncssh.generate_private_key("ssh-ed25519") for _ in range(2))
    pinned, other = (canonical_host_key(k.export_public_key()) for k in (local_key, remote_key))
    local(pinned, other)
    windows(pinned, other)
    await remote_only(root, local_key, remote_key)
    print("PASS Python mocks: UID, Windows aliases, first-use boundaries; no SSH traffic", flush=True)
